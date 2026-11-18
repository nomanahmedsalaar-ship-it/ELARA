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
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request, Depends, status, WebSocket, WebSocketDisconnect
from jose import JWTError
from elara.api.auth_routes import _decode_access_token, has_permission

from elara.visuals.bridge import VisualEventBridge
from elara.visuals.engine import get_default as get_engine
from elara.visuals.hologram import HologramChoreography, HologramState
from elara.visuals.town import AgentSnapshot, AgentTown
from elara.visuals.voice import Language, LanguageMode, VoiceController

logger = logging.getLogger("elara.api.visuals")

# ---------------------------------------------------------------------------
# Global visual state (created once in lifespan, shared by routes + WS)
# ---------------------------------------------------------------------------

visual_bridge: VisualEventBridge | None = None
voice_controller: VoiceController | None = None
hologram: HologramChoreography | None = None

router = APIRouter(prefix="/v1/visuals", tags=["visuals"])


# -- helper ---------------------------------------------------------------

def _get_bridge() -> VisualEventBridge:
    if visual_bridge is None:
        raise RuntimeError("VisualEventBridge not initialised. Call lifespan first.")
    return visual_bridge


def _get_voice() -> VoiceController:
    if voice_controller is None:
        raise RuntimeError("VoiceController not initialised. Call lifespan first.")
    return voice_controller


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


def _voice_auth_required(request: Request) -> None:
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
    if not role or not has_permission(role, "editor"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Voice editor role required",
        )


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


@router.get("/town")
def town_snapshot() -> dict[str, Any]:
    """Current Agent Town state: agents as entities, active tasks, event log."""
    return _get_bridge().town().snapshot().to_dict()


@router.get("/log")
def visual_event_log(limit: int = 50) -> dict[str, Any]:
    """Recent REAL system events observed by the visual layer (not rendered)."""
    return {"events": _get_bridge().recent_events(limit=limit)}


@router.get("/hologram/state")
def hologram_state() -> dict[str, Any]:
    if hologram is None:
        return {
            "state": HologramState.ABSENT.value,
            "phase": "absent",
            "elapsed": 0.0,
            "progress": 0.0,
            "ambient": 0.0,
        }
    snap = hologram.snapshot()
    return {
        "state": snap.state.value,
        "phase": snap.phase.value,
        "elapsed": snap.elapsed,
        "progress": snap.progress,
        "ambient": snap.ambient,
    }


@router.post("/hologram/arrive")
def hologram_arrive() -> dict[str, Any]:
    """Commit an owner-presence arrival, triggered by a real owner signal.

    Example real triggers: the runtime started; the owner signs in through
    the UI; the desktop session becomes available. The hologram sequence
    advances only after this request is committed.
    """
    global hologram
    if hologram is None:
        hologram = HologramChoreography()
    hologram.arrive()
    return {
        "arrived": True,
        "state": hologram.sequence.state.value,
        "phase": hologram.sequence.phase.value,
        "at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/hologram/dismiss")
def hologram_dismiss() -> dict[str, Any]:
    """Deliberately dismiss the hologram (owner leaves, session ends)."""
    global hologram
    if hologram is None:
        hologram = HologramChoreography()
    hologram.dismiss()
    return {
        "dismissed": True,
        "state": hologram.sequence.state.value,
        "phase": hologram.sequence.phase.value,
        "at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/voice/speak", dependencies=[Depends(_voice_auth_required)])
def voice_speak(payload: dict[str, Any]) -> dict[str, Any]:
    """Speak (or queue) text through the voice pipeline - interruptible."""
    controller = _get_voice()
    text = str(payload.get("text", "")).strip()
    language = payload.get("language", "auto")
    if not text:
        return {"error": "text is required"}
    job = controller.speak(text, language=language)
    return {"ok": True, "job": job.to_dict(), "status": controller.status.to_dict()}


@router.post("/voice/interrupt", dependencies=[Depends(_voice_auth_required)])
def voice_interrupt() -> dict[str, Any]:
    """Barge-in: cancel the in-flight utterance."""
    controller = _get_voice()
    ok = controller.interrupt()
    return {"ok": ok, "status": controller.status.to_dict()}


@router.post("/voice/language", dependencies=[Depends(_voice_auth_required)])
def voice_language(payload: dict[str, Any]) -> dict[str, Any]:
    """Switch the active voice language: en | ur | auto."""
    controller = _get_voice()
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


@router.get("/voice/status", dependencies=[Depends(_voice_auth_required)])
def voice_status() -> dict[str, Any]:
    return {
        "status": _get_voice().status.to_dict(),
        "providers": _get_voice().providers(),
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


def register_routes(app: FastAPI, agents: list[dict[str, Any]] | None = None) -> None:
    """Create the visual layer and attach the REST + WebSocket surface.

    ``agents`` - optional agent roster (name/kind/x/y) used to seed the town.
                 When omitted a new, empty town is created.
    """
    global visual_bridge, voice_controller, hologram

    # 1. Visual layer: EventBus -> AgentTown bridge (real events only)
    town = AgentTown(agents=[])
    _seed_town(town, agents)
    visual_bridge = VisualEventBridge(town=town)
    app.state.visual_bridge = visual_bridge

    # 2. Voice pipeline: free-first, pluggable providers
    voice_controller = VoiceController()
    app.state.voice_controller = voice_controller

    # 3. Hologram choreography
    hologram = HologramChoreography()

    # 4. Broadcast channel: push visual payloads to WebSocket clients
    clients: set[WebSocket] = set()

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
        if not role or not has_permission(role, "editor"):
            await websocket.close(code=4403)
            return
        await websocket.accept()
        clients.add(websocket)
        try:
            # Full snapshot on connect so the 3D client can sync
            snap = visual_bridge.town().snapshot()
            await websocket.send_json(
                {
                    "type": "town_snapshot",
                    "data": snap.to_dict(),
                    "hologram": (
                        hologram.snapshot().to_dict() if hologram else {}
                    ),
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
                if msg.get("type") == "voice_text" and voice_controller is not None:
                    text = str(msg.get("text", "")).strip()
                    if text:
                        voice_controller.speak(text, language="auto")
                elif msg.get("type") == "voice_switch":
                    voice_controller.set_language(
                        msg.get("language", "auto"), msg.get("mode", "auto")
                    )
                elif msg.get("type") == "voice_interrupt":
                    voice_controller.interrupt()

        pump_task = asyncio.create_task(_pump())
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            clients.discard(websocket)
            pump_task.cancel()
            try:
                await pump_task
            except (asyncio.CancelledError, Exception):
                pass

    # 5. Mount REST routes
    app.include_router(router)
