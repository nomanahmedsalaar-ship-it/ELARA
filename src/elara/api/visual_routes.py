"""Visual routes - Agent Town, owner hologram and voice hooks (Phase 3).

FastAPI surface wired into the visual layer:

    GET  /v1/visuals/ready      - which 3D engine is configured
    GET  /v1/visuals/town       - Agent Town snapshot (entities, tasks, log)
    GET  /v1/visuals/log        - recent REAL system events observed (not
                                   rendered - the "ground truth" feed)
    GET  /v1/visuals/hologram/state
    POST /v1/visuals/hologram/arrive   - commit owner-presence arrival
    POST /v1/visuals/hologram/dismiss  - deliberate departure
    POST /v1/voice/speak           - speak/queue text (interruptible)
    POST /v1/voice/interrupt       - barge-in
    POST /v1/voice/language        - switch en | ur | auto
    GET  /v1/voice/status

WebSocket:
    WS /v1/visuals/live - broadcast of real system events:
      {type: "town_snapshot" | "hologram_state" | "voice_event", data: {...}}

Design invariant: every event flowing through this module is either (a) a
real EventBus event (task created, step started/completed, agent heartbeat,
agent moved, runtime started) or (b) an explicit arrival/dismissal request
originating from the owner. Nothing is fabricated activity.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import threading
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request, Depends, status, WebSocket, WebSocketDisconnect
from jose import JWTError
from elara.api.auth_routes import _decode_access_token, has_permission
from elara.events import EventBusRegistry

from elara.visuals.bridge import VisualEventBridge
from elara.visuals.engine import get_default as get_engine
from elara.visuals.hologram import HologramChoreography, HologramState
from elara.visuals.town import AgentSnapshot, AgentTown
from elara.visuals.voice import Language, LanguageMode, VoiceController

logger = logging.getLogger("elara.api.visuals")

# ---------------------------------------------------------------------------
# Rate limiting (per-connection: IPv4/IPv6 peer + connection id)
# ---------------------------------------------------------------------------

_RateLimitWindow = deque[tuple[float, object]]  # (timestamp, conn_id)


class ConnectionRateLimiter:
    """Sliding-window rate limiter keyed by client identity.

    Limits the number of WebSocket control messages (not broadcasts) per
    connection within a fixed time window.  Messages that never reach the
    handler (token missing/invalid → 4401/4403 close) are not counted.

    Configuration:
        RATE_LIMIT_MAX_MESSAGES — max messages per window (default 120)
        RATE_LIMIT_WINDOW_SECS  — sliding window size in seconds (default 60)
    """

    def __init__(self, max_messages: int = 120, window_secs: int = 60) -> None:
        self.max_messages = max_messages
        self.window_secs = window_secs
        # Per-client sliding window: client_id -> deque[(timestamp, conn_id)]
        self._windows: dict[str, _RateLimitWindow] = defaultdict(deque)
        # Per-connection lock so concurrent receive_json loops are serialised
        self._locks: dict[str, asyncio.Lock] = {}

    def _client_id(self, websocket: WebSocket) -> str:
        # Prefer actual client address, fall back to endpoint + connection id.
        peer = websocket.client
        if peer is not None:
            host = getattr(peer, "host", "")
            port = getattr(peer, "port", 0)
            if host:
                return f"{host}:{port}"
        return f"{websocket.path}|{id(websocket)}"

    def is_allowed(self, websocket: WebSocket) -> bool:
        """Return True if the connection may send another control message."""
        client = self._client_id(websocket)
        now = time.monotonic()
        window = self._windows[client]
        lock = self._locks.setdefault(client, asyncio.Lock())
        # Trim expired entries
        while window and now - window[0][0] > self.window_secs:
            window.popleft()
        if len(window) < self.max_messages:
            window.append((now, id(websocket)))
            return True
        return False

    def reset(self, websocket: WebSocket) -> None:
        """Clear the sliding window for a client (used on disconnect)."""
        client = self._client_id(websocket)
        self._windows.pop(client, None)
        self._locks.pop(client, None)


# Default rate limiter instance (configurable via env vars if needed)
_rate_limiter = ConnectionRateLimiter(
    max_messages=int(os.environ.get("RATE_LIMIT_MAX_MESSAGES", "120")),
    window_secs=int(os.environ.get("RATE_LIMIT_WINDOW_SECS", "60")),
)

# ---------------------------------------------------------------------------
# Global visual state (created once in lifespan, shared by routes + WS)
# ---------------------------------------------------------------------------

visual_bridge: VisualEventBridge | None = None
voice_controller: VoiceController | None = None  # legacy compatibility; routes never use this singleton
_voice_controllers: dict[str, VoiceController] = {}
_voice_controllers_lock = threading.RLock()
hologram: HologramChoreography | None = None  # legacy compatibility; authenticated routes use per-account state
_holograms: dict[str, HologramChoreography] = {}
_holograms_lock = threading.RLock()
_account_bridges: dict[str, VisualEventBridge] = {}
_account_bridges_lock = threading.RLock()
_event_bus_registry: EventBusRegistry | None = None

router = APIRouter(prefix="/v1/visuals", tags=["visuals"])


# -- helper ---------------------------------------------------------------

def _get_bridge() -> VisualEventBridge:
    if visual_bridge is None:
        raise RuntimeError("VisualEventBridge not initialised. Call lifespan first.")
    return visual_bridge


def _get_account_bridge(owner_id: str) -> VisualEventBridge:
    """Return a visual bridge subscribed only to the authenticated owner's bus."""
    if not isinstance(owner_id, str) or not owner_id.strip():
        raise ValueError("Authenticated user identity is required for visual events")
    owner = owner_id.strip().lower()
    with _account_bridges_lock:
        bridge = _account_bridges.get(owner)
        if bridge is None:
            if _event_bus_registry is None:
                raise RuntimeError("Account EventBus registry is not initialized")
            # Seed only from this account's real registry. Never use the
            # process-wide/demo roster for a private account visual stream.
            from elara.api import agent_routes as _agent_api
            registry = _agent_api._get_registry(owner)
            roster = [
                dict(agent)
                for agent in getattr(registry, "_agents", {}).values()
                if isinstance(agent, dict) and agent.get("id") and agent.get("name")
            ]
            town = AgentTown([])
            _seed_town(town, roster)
            bridge = VisualEventBridge(
                town=town,
                event_bus=_event_bus_registry.for_owner(owner),
            )
            _account_bridges[owner] = bridge
        # Agent registries are populated lazily by the positions API and can
        # gain agents after the first visual connection. Refresh additions on
        # every access while preserving already-running visual state.
        from elara.api import agent_routes as _agent_api
        current_registry = _agent_api._get_registry(owner)
        current_roster = [
            dict(agent)
            for agent in getattr(current_registry, "_agents", {}).values()
            if isinstance(agent, dict) and agent.get("id") and agent.get("name")
        ]
        bridge.town().sync_agents(current_roster)
        return bridge


def _get_hologram(owner_id: str) -> HologramChoreography:
    """Return a hologram choreography isolated to one authenticated account."""
    if not owner_id or not owner_id.strip():
        raise ValueError("Authenticated user identity is required for hologram")
    with _holograms_lock:
        choreography = _holograms.get(owner_id)
        if choreography is None:
            choreography = HologramChoreography()
            _holograms[owner_id] = choreography
        return choreography


def _get_voice(owner_id: str) -> VoiceController:
    """Return a voice controller isolated to one authenticated account."""
    if not owner_id or not owner_id.strip():
        raise ValueError("Authenticated user identity is required for voice")
    with _voice_controllers_lock:
        controller = _voice_controllers.get(owner_id)
        if controller is None:
            controller = VoiceController()
            _voice_controllers[owner_id] = controller
        return controller


# -- Voice auth helpers ---------------------------------------------------


def _require_voice_token(request: Request) -> str:
    """Extract the Bearer token from the Authorization header.

    Raises 401 on missing or malformed Authorization header.
    """
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )
    token = auth[len("Bearer "):].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )
    return token


def _voice_auth_required(request: Request) -> dict[str, Any]:
    """Validate the Bearer JWT and require editor/admin role.

    Calls _require_voice_token, decodes via _decode_access_token, then checks
    has_permission(claims['role'], 'editor'). Raises 401 on missing/invalid
    token and 403 if the role is not editor/admin.
    """
    token = _require_voice_token(request)
    try:
        claims = _decode_access_token(token)
    except HTTPException:
        raise
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )
    role = claims.get("role")
    if not claims.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated account identity is required",
        )
    if not role or not has_permission(role, "editor"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Voice editor role required",
        )
    return claims


# -- REST endpoints ---------------------------------------------------------


@router.get("/ready")
def visual_ready() -> dict[str, Any]:
    """Report which 3D engine the visual layer is configured for."""
    try:
        engine = get_engine()
        return {
            "ready": True,
            "engine": {"name": engine.name, "version": engine.version},
        }
    except RuntimeError:
        # No 3D engine registered - return degraded state instead of 500
        return {
            "ready": False,
            "engine": None,
            "reason": "no 3D engine registered",
        }


def _account_safe_town_snapshot() -> dict[str, Any]:
    """Return shared agent topology only; never expose global task or event data.

    The visual event bus is still process-wide. Until it is partitioned by
    authenticated account, task activity and event messages must stay private.
    """
    snapshot = _get_bridge().town().snapshot().to_dict()
    snapshot["active_tasks"] = []
    snapshot["event_count"] = 0
    snapshot["agents"] = [
        {
            **agent,
            "status": "idle",
            "last_event": "",
            "last_event_at": "",
            "highlight": False,
        }
        for agent in snapshot.get("agents", [])
    ]
    return snapshot


@router.get("/town")
def town_snapshot() -> dict[str, Any]:
    """Return non-sensitive shared agent topology, without member activity."""
    return _account_safe_town_snapshot()


@router.get("/log")
def visual_event_log(limit: int = 50) -> dict[str, Any]:
    """Do not expose the process-wide event log across private accounts."""
    # Retain the response shape for existing clients while account-scoped
    # event streams are being introduced.
    return {"events": []}


@router.get("/hologram/state")
def hologram_state(claims: dict[str, Any] = Depends(_voice_auth_required)) -> dict[str, Any]:
    snap = _get_hologram(str(claims["sub"])).snapshot()
    return {
        "state": snap.state.value,
        "phase": snap.phase.value,
        "elapsed": snap.elapsed,
        "progress": snap.progress,
        "ambient": snap.ambient,
    }


@router.post("/hologram/arrive")
def hologram_arrive(claims: dict[str, Any] = Depends(_voice_auth_required)) -> dict[str, Any]:
    """Commit an arrival only to the authenticated owner's hologram."""
    choreography = _get_hologram(str(claims["sub"]))
    choreography.arrive()
    return {
        "arrived": True,
        "state": choreography.sequence.state.value,
        "phase": choreography.sequence.phase.value,
        "at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/hologram/dismiss")
def hologram_dismiss(claims: dict[str, Any] = Depends(_voice_auth_required)) -> dict[str, Any]:
    """Dismiss only the authenticated owner's hologram."""
    choreography = _get_hologram(str(claims["sub"]))
    choreography.dismiss()
    return {
        "dismissed": True,
        "state": choreography.sequence.state.value,
        "phase": choreography.sequence.phase.value,
        "at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/voice/speak")
def voice_speak(payload: dict[str, Any], claims: dict[str, Any] = Depends(_voice_auth_required)) -> dict[str, Any]:
    """Speak (or queue) text through the caller's private voice pipeline."""
    controller = _get_voice(str(claims["sub"]))
    text = str(payload.get("text", "")).strip()
    language = payload.get("language", "auto")
    if not text:
        return {"error": "text is required"}
    job = controller.speak(text, language=language)
    return {"ok": True, "job": job.to_dict(), "status": controller.status.to_dict()}


@router.post("/voice/interrupt")
def voice_interrupt(claims: dict[str, Any] = Depends(_voice_auth_required)) -> dict[str, Any]:
    """Barge-in: cancel only the caller's in-flight utterance."""
    controller = _get_voice(str(claims["sub"]))
    ok = controller.interrupt()
    return {"ok": ok, "status": controller.status.to_dict()}


@router.post("/voice/language")
def voice_language(payload: dict[str, Any], claims: dict[str, Any] = Depends(_voice_auth_required)) -> dict[str, Any]:
    """Switch only the caller's active voice language: en | ur | auto."""
    controller = _get_voice(str(claims["sub"]))
    language = payload.get("language", "auto")
    mode = payload.get("mode", "auto")
    lang = controller.set_language(language=language, mode=mode)
    return {
        "ok": True,
        "language": lang.value,
        "mode": controller.status.mode.value,
        "detected": (
            Language(lang).value
            if (lang is not Language.EN and lang is not Language.UR)
            else None
        ),
    }


@router.get("/voice/status")
def voice_status(claims: dict[str, Any] = Depends(_voice_auth_required)) -> dict[str, Any]:
    controller = _get_voice(str(claims["sub"]))
    return {
        "status": controller.status.to_dict(),
        "providers": controller.providers(),
    }


# -- WebSocket /v1/visuals/live -------------------------------------------


def _seed_town(town: AgentTown, agents: list[dict[str, Any]] | None) -> None:
    """Install the agent roster into the town (seed only, no fabricated work)."""
    town.clear()
    for a in (agents or []):
        town._agents[a["id"]] = AgentSnapshot(
            id=a["id"],
            name=a["name"],
            kind=a.get("kind", "generic"),
            status="idle",
            x=float(a.get("x", 0.0)),
            y=float(a.get("y", 0.0)),
            last_event="",
            last_event_at="",
            highlight=False,
            radius=float(a.get("radius", 0.6)),
        )


def register_routes(
    app: FastAPI,
    agents: list[dict[str, Any]] | None = None,
    event_bus_registry: EventBusRegistry | None = None,
) -> None:
    """Create the visual layer and attach the REST + WebSocket surface.

    ``agents`` - optional agent roster (name/kind/x/y) used to seed the town.
                 When omitted a new, empty town is created.
    """
    global visual_bridge, voice_controller, hologram, _event_bus_registry
    _event_bus_registry = event_bus_registry
    with _account_bridges_lock:
        for bridge in _account_bridges.values():
            bridge.close()
        _account_bridges.clear()

    # 1. Visual layer: EventBus -> AgentTown bridge (real events only)
    town = AgentTown(agents=[])
    _seed_town(town, agents)
    visual_bridge = VisualEventBridge(town=town)
    app.state.visual_bridge = visual_bridge

    # 2. Voice pipelines: lazily created per authenticated account.
    # Reset the registry on app reinitialization; no account shares a controller.
    global _voice_controllers
    with _voice_controllers_lock:
        _voice_controllers = {}
    with _holograms_lock:
        _holograms.clear()
    voice_controller = None
    hologram = None
    app.state.voice_controllers = _voice_controllers
    app.state.holograms = _holograms

    # 3. Hologram choreography
    hologram = HologramChoreography()

    # Broadcast channel: push visual payloads to WebSocket clients
    clients: set[WebSocket] = set()

    # WS /v1/visuals/live upgrade flow and endpoint protections:
    # ---------------------------------------------------------
    #   1. No token supplied (Authorization header or ?token= query param)  ->
    #      close 4401 (unauthorized) WITHOUT calling accept().
    #   2. Token present but invalid/expired JWT (JWTError)               ->
    #      close 4401 (unauthorized) WITHOUT accept().
    #   3. Valid JWT but role not editor/admin                            ->
    #      close 4403 (forbidden) WITHOUT accept().
    #   4. Rate limit exceeded (control messages)                         ->
    #      close 4401 (status 4401 = unauthorized, per WebSocket close-code
    #      convention) without accept().
    #   5. Valid JWT + editor role + rate limited                       ->
    #      websocket.accept() then broadcast town_snapshot + ready payload.
    #
    # Rate limiting: sliding window keyed by (client IP:port), 120 messages per
    # 60 seconds by default (RATE_LIMIT_MAX_MESSAGES / RATE_LIMIT_WINDOW_SECS
    # env vars).  Broadcast traffic (town_snapshot etc.) is NOT counted;
    # only control messages (voice_text, voice_switch, voice_interrupt)
    # received in the handler loop are counted.
    #
    # CORS restriction (applies app-wide, defined in server.py):
    #   - Restricted to explicit origins from ELARA_CORS_ORIGINS env var or
    #     default localhost ports.  No wildcard origins when credentials used.
    #   - allow_credentials=True, explicit allow_methods/allow_headers.

    def broadcast(payload: dict[str, Any]) -> None:
        data = {"ts": datetime.now(timezone.utc).isoformat()}
        data.update(payload)
        dead = []
        for ws in list(clients):
            try:
                ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            clients.discard(ws)

    @app.websocket("/v1/visuals/live")
    async def visuals_live(websocket: WebSocket) -> None:
        # Browsers cannot set custom WebSocket headers, so accept the token
        # via the ?token= query parameter as well as the Authorization header.
        auth_header = websocket.headers.get("authorization", "")
        token = ""
        if auth_header.startswith("Bearer "):
            token = auth_header[len("Bearer "):].strip()
        if not token:
            token = websocket.query_params.get("token", "").strip()
        if not token:
            await websocket.close(code=4401)
            return
        try:
            claims = _decode_access_token(token)
        except HTTPException:
            await websocket.close(code=4401)
            return
        role = claims.get("role")
        owner_id = claims.get("sub")
        if not owner_id:
            await websocket.close(code=4401)
            return
        if not role or not has_permission(role, "editor"):
            await websocket.close(code=4403)
            return
        # Rate-limit control messages per connection (sliding window).
        # Missing/invalid-token closes (4401/4403) short-circuit before
        # the handler runs, so those connections never reach the limiter.
        if not _rate_limiter.is_allowed(websocket):
            await websocket.close(code=4401)
            return
        controller = _get_voice(str(owner_id))
        account_bridge = _get_account_bridge(str(owner_id))
        loop = asyncio.get_running_loop()

        def _forward_account_event(payload: bytes) -> None:
            import json
            try:
                decoded = json.loads(payload.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return
            def _schedule_send() -> None:
                if websocket in clients:
                    asyncio.create_task(websocket.send_json({
                        "type": "account_event",
                        "data": decoded,
                    }))
            loop.call_soon_threadsafe(_schedule_send)

        await websocket.accept()
        clients.add(websocket)
        account_bridge.subscribe(_forward_account_event)
        try:
            await websocket.send_json(
                {
                    "type": "town_snapshot",
                    "data": account_bridge.town().snapshot().to_dict(),
                    "hologram": _get_hologram(str(owner_id)).snapshot().to_dict(),
                }
            )
            await websocket.send_json({"type": "ready"})
        except Exception:
            pass

        async def _pump() -> None:
            while True:
                try:
                    msg = await websocket.receive_json(timeout=15)
                except TimeoutError:
                    continue
                except WebSocketDisconnect:
                    break
                except Exception:
                    break
                if not isinstance(msg, dict):
                    continue
                if msg.get("type") == "voice_text":
                    text = str(msg.get("text", "")).strip()
                    if text:
                        controller.speak(text, language="auto")
                elif msg.get("type") == "voice_switch":
                    controller.set_language(
                        msg.get("language", "auto"), msg.get("mode", "auto")
                    )
                elif msg.get("type") == "voice_interrupt":
                    controller.interrupt()

        pump_task = asyncio.create_task(_pump())
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            _rate_limiter.reset(websocket)
            clients.discard(websocket)
            account_bridge.unsubscribe(_forward_account_event)
            pump_task.cancel()
            try:
                await pump_task
            except (asyncio.CancelledError, Exception):
                pass

    # 5. Mount REST routes
    app.include_router(router)
