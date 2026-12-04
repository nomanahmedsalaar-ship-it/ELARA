"""ELARA Onboarding Engine — consolidated first-run setup.

Unifies:
- Wizard page at GET /onboarding/ (template-driven, localhost-only)
- Programmatic API at /v1/onboarding/* (follows /v1/* auth rules)
- WhatsApp QR flow at /onboarding/whatsapp/* (reuses neonize worker)

State: $ELARA_DATA_DIR/onboarding_state.json (or ./data/onboarding_state.json)
Auth: /onboarding/* public on localhost; /v1/onboarding/* follows API middleware
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import secrets
import sqlite3
import threading
import asyncio
import aiohttp
import qrcode
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from pydantic import ValidationError

import inspect
import ipaddress

logger = logging.getLogger("elara.api.onboarding")

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
# Wizard page + WhatsApp endpoints (public on localhost)
wizard_router = APIRouter(prefix="/onboarding", tags=["onboarding-wizard"])
# Programmatic API (follows /v1/* auth rules)
api_router = APIRouter(prefix="/onboarding", tags=["onboarding-api"])

# ---------------------------------------------------------------------------
# Feature flag
# ---------------------------------------------------------------------------
def onboarding_enabled() -> bool:
    return os.environ.get("ELARA_ONBOARDING_ENABLED", "true").strip().lower() != "false"


# ---------------------------------------------------------------------------
# State persistence
# ---------------------------------------------------------------------------
def _state_path() -> Path:
    """Resolve the onboarding state file path."""
    env_dir = os.environ.get("ELARA_DATA_DIR")
    if env_dir:
        return Path(env_dir) / "onboarding_state.json"
    return Path("data") / "onboarding_state.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fresh_state() -> dict[str, Any]:
    """Return the canonical empty onboarding state (fresh install)."""
    return {
        "created_at": _now(),
        "updated_at": _now(),
        "completed_at": None,
        "first_admin": {
            "email": None,
            "name": None,
            "role": "admin",
        },
        "providers": {
            "ollama_url": None,
            "default_model": None,
        },
        "whatsapp": {
            "device_jid": None,
            "status": "not_started",
        },
        "steps": {
            "welcome": False,
            "admin": False,
            "providers": False,
            "whatsapp": False,
            "done": False,
        },
        "current_step": "welcome",
        "error": None,
        "require_password_change": False,
    }


def _load_state() -> dict[str, Any]:
    """Load persisted state; return a fresh state when nothing is saved."""
    path = _state_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (json.JSONDecodeError, OSError):
            logger.warning("Onboarding state file at %s was unreadable; starting fresh", path)
    return _fresh_state()


def _save_state(state: dict[str, Any]) -> None:
    """Atomically persist state with restrictive permissions."""
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Ensure parent dir is 0700
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    # Restrict to owner-only (0600) — prevents credential leakage
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    logger.debug("Onboarding state saved to %s", path)


def _complete_step(state: dict[str, Any], step: str) -> None:
    if step in state.get("steps", {}):
        state["steps"][step] = True
    state["current_step"] = step


def _readiness(state: dict[str, Any], request: Request | None = None) -> dict[str, Any]:
    """Return the readiness state for the wizard page after a step completes.

    Returns the same shape as GET /onboarding/check_ready so the frontend can
    render progress accurately.
    """
    steps = state.get("steps", {})
    all_done = all(steps.values()) and bool(state.get("completed_at"))
    first_admin = bool(state.get("first_admin", {}).get("email"))
    ready = all_done and first_admin
    return {
        "ready": ready,
        "first_run": not bool(state.get("completed_at")),
        "completed": bool(state.get("completed_at")),
        "current_step": state.get("current_step"),
        "steps": state.get("steps", {}),
        "first_admin": state.get("first_admin"),
        "first_admin_email": state.get("first_admin", {}).get("email"),
        "providers": state.get("providers"),
        "whatsapp": state.get("whatsapp"),
        "wizard_url": str(request.base_url).rstrip("/") + "/onboarding/" if request else "/onboarding/",
        "why_not_ready": _why_not_ready(state),
    }


def _mark_completed(state: dict[str, Any], email: str | None = None) -> None:
    state["completed_at"] = _now()
    if email:
        state["first_admin"]["email"] = email
        state["first_admin"]["role"] = "admin"
    state["steps"]["done"] = True
    state["current_step"] = "done"


def _why_not_ready(state: dict[str, Any]) -> str | None:
    if state.get("completed_at"):
        return None
    if not state.get("steps", {}).get("done"):
        return "onboarding steps not yet completed"
    if not state.get("first_admin", {}).get("email"):
        return "no first admin account configured"
    return "setup incomplete"


# ---------------------------------------------------------------------------
# Pydantic models (programmatic API)
# ---------------------------------------------------------------------------
class CompleteRequest(BaseModel):
    """Payload for POST /v1/onboarding/complete."""
    step: str = Field(pattern="^(environment|dashboard|ai_provider|whatsapp|complete)$")
    data: dict[str, Any] = Field(default_factory=dict)


class WizardCompleteRequest(BaseModel):
    """Payload for POST /onboarding/complete (wizard page)."""
    # Admin step fields
    email: str = Field(default="", min_length=0, description="First admin email")
    password: str = Field(default="", min_length=0, max_length=128, description="First admin password")
    name: str = Field(default="", min_length=0, max_length=200, description="First admin display name")
    role: str = Field(default="admin", pattern="^(admin|editor|viewer)$", description="First admin role")
    # Providers step fields
    providers: Optional[dict[str, Any]] = Field(default=None, description="Provider configuration")

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        import re
        value = value.strip().lower()
        if not value:
            return value
        # Strict email validation: reject SQL injection patterns, only allow RFC-compliant emails
        if not re.match(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$", value):
            raise ValueError("a valid email address is required")
        return value

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        if not value:
            return value
        if len(value) < 6:
            raise ValueError("password must be at least 6 characters")
        return value

    def is_admin_step(self) -> bool:
        """True if this is an admin step (has email/password)."""
        return bool(self.email and self.password)

    def is_providers_step(self) -> bool:
        """True if this is a providers step (has providers data)."""
        return self.providers is not None


class ResetRequest(BaseModel):
    """Payload for POST /onboarding/reset and POST /v1/onboarding/reset."""
    confirm: bool = Field(default=False, description="Set true to force a reset")


# ---------------------------------------------------------------------------
# Route helpers
# ---------------------------------------------------------------------------
def _is_loopback_request(request: Request) -> bool:
    """Trust only an actual loopback peer; never infer locality from forwarded headers."""
    remote = request.client.host if request.client else ""
    if remote.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(remote).is_loopback
    except ValueError:
        return False


def _gate(func):
    """Keep the first-run wizard available only to local clients."""
    @wraps(func)
    async def wrapper(request: Request):
        if not onboarding_enabled():
            raise HTTPException(status_code=404, detail="Onboarding wizard is disabled")
        if not _is_loopback_request(request):
            raise HTTPException(
                status_code=403,
                detail="Onboarding wizard is only available from localhost",
            )
        if inspect.iscoroutinefunction(func):
            return await func(request)
        return func(request)
    return wrapper


async def _read_json(request: Request) -> dict[str, Any]:
    """Safely read and parse the JSON body of a request."""
    try:
        return await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Expected a JSON body") from None


def _parse_complete_request(raw: dict[str, Any]) -> CompleteRequest:
    try:
        return CompleteRequest(**raw)
    except ValidationError as exc:
        detail = "; ".join(
            f"{_input_desc(e['input'])}: {e['msg']}"
            for e in exc.errors()
        )
        raise HTTPException(status_code=422, detail=detail) from None


def _parse_wizard_complete(raw: dict[str, Any]) -> WizardCompleteRequest:
    try:
        return WizardCompleteRequest(**raw)
    except ValidationError as exc:
        detail = "; ".join(
            f"{_input_desc(e['input'])}: {e['msg']}"
            for e in exc.errors()
        )
        raise HTTPException(status_code=422, detail=detail) from None


def _parse_reset_request(raw: dict[str, Any]) -> ResetRequest:
    try:
        return ResetRequest(**raw)
    except ValidationError as exc:
        detail = "; ".join(
            f"{_input_desc(e['input'])}: {e['msg']}"
            for e in exc.errors()
        )
        raise HTTPException(status_code=422, detail=detail) from None


def _input_desc(input_val: Any) -> str:
    if isinstance(input_val, dict):
        return ", ".join(f"{k}={v}" for k, v in input_val.items())
    return str(input_val)


# ---------------------------------------------------------------------------
# Origin/CSRF protection for state-changing endpoints
# ---------------------------------------------------------------------------
def _check_origin(request: Request) -> None:
    """
    Validate Origin header for POST/PUT/DELETE to prevent CSRF.
    Allowed: requests from localhost (same host), curl without Origin.
    """
    origin = request.headers.get("origin")
    if not origin:
        # Allow curl/no-Origin from localhost
        host = request.headers.get("host", "")
        if host.startswith("127.0.0.1") or host.startswith("localhost"):
            return
        # Missing Origin from non-localhost - reject
        raise HTTPException(status_code=400, detail="Missing Origin header")
    
    # Validate origin matches our host
    host = request.headers.get("host", "")
    if not host:
        raise HTTPException(status_code=400, detail="Missing Host header")
    
    # Parse origin host
    try:
        from urllib.parse import urlparse
        origin_host = urlparse(origin).netloc
        # Allow same host
        if origin_host == host:
            return
        # Allow localhost variants
        if origin_host in ("127.0.0.1", "localhost", "[::1]") and host in ("127.0.0.1", "localhost", "[::1]"):
            return
    except Exception:
        pass
    
    raise HTTPException(status_code=403, detail="Invalid Origin")


# ---------------------------------------------------------------------------
# Wizard page endpoint (GET /onboarding/)
# ---------------------------------------------------------------------------
@wizard_router.get("/", response_class=HTMLResponse)
@_gate
def onboarding_page(request: Request) -> HTMLResponse:
    """Serve the self-contained onboarding wizard page."""
    template_env = os.environ.get("ELARA_ONBOARDING_TEMPLATE")
    template_path = Path(template_env) if template_env else (
        Path(__file__).resolve().parent / "templates" / "onboarding.html"
    )
    try:
        html = template_path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.exception("Unable to read onboarding template %s", template_path)
        raise HTTPException(status_code=500, detail="Onboarding template unavailable") from exc
    return HTMLResponse(content=html, status_code=200)


# ---------------------------------------------------------------------------
# Wizard state endpoints (public on localhost)
# ---------------------------------------------------------------------------
@wizard_router.get("/check_ready")
@_gate
def check_ready(request: Request) -> dict[str, Any]:
    """Return the readiness summary used to decide whether to show the wizard."""
    state = _load_state()
    steps = state.get("steps", {})
    all_done = all(steps.values()) and bool(state.get("completed_at"))
    first_admin = bool(state.get("first_admin", {}).get("email"))
    ready = all_done and first_admin
    return {
        "enabled": True,
        "ready": ready,
        "first_run": not bool(state.get("completed_at")),
        "completed": bool(state.get("completed_at")),
        "current_step": state.get("current_step"),
        "steps": state.get("steps", {}),
        "first_admin": state.get("first_admin"),
        "providers": state.get("providers"),
        "whatsapp": state.get("whatsapp"),
        "wizard_url": str(request.base_url).rstrip("/") + "/onboarding/",
        "why_not_ready": _why_not_ready(state),
    }


@wizard_router.post("/complete")
@_gate
async def complete_onboarding(request: Request) -> dict[str, Any]:
    """Progressive first-run setup from the wizard page.

    The wizard calls this endpoint multiple times, each time submitting one
    step's data:
      - admin:  {email, password, name, role}
      - providers: {providers: {ollama_url, default_model}}
      - whatsapp: any body (skipped in flow, no data needed)
      - done: placeholder (calls /onboarding/reset to start over is separate)

    Each call advances ONLY the step that was just completed, unlike the
    programmatic /v1/onboarding/complete which advances one step per call.
    """
    _check_origin(request)
    raw = await _read_json(request)
    try:
        payload = _parse_wizard_complete(raw)
    except ValidationError as exc:
        detail = "; ".join(
            f"{_input_desc(e['input'])}: {e['msg']}" for e in exc.errors()
        )
        raise HTTPException(status_code=422, detail=detail) from None

    state = _load_state()

    # ---- Admin step: save first admin credentials ----
    if payload.is_admin_step():
        if payload.email:
            state["first_admin"]["email"] = payload.email
        if payload.name:
            state["first_admin"]["name"] = payload.name
        if payload.role:
            state["first_admin"]["role"] = payload.role
        if payload.password:
            # Password is validated but intentionally not persisted (client-facing)
            state["require_password_change"] = True

    # ---- Providers step: save provider configuration ----
    if payload.is_providers_step():
        if payload.providers:
            if "ollama_url" in payload.providers:
                state["providers"]["ollama_url"] = payload.providers["ollama_url"]
            if "default_model" in payload.providers:
                state["providers"]["default_model"] = payload.providers["default_model"]

    # ---- WhatsApp step: nothing to save on skip ----
    if payload.providers is None and not payload.is_admin_step():
        # WhatsApp skip (or other placeholder step): no state change needed
        pass

    # ---- Determine which step just completed and advance it ----
    if payload.is_admin_step():
        _complete_step(state, "admin")
    elif payload.is_providers_step():
        _complete_step(state, "providers")
    elif payload.providers is None and state["steps"].get("whatsapp"):
        # whatsapp already completed → this is the final "done" step
        _complete_step(state, "done")
    elif payload.providers is None:
        _complete_step(state, "whatsapp")

    # Mark welcome as complete on the first step submission (admin step)
    if payload.is_admin_step() and not state["steps"].get("welcome"):
        state["steps"]["welcome"] = True

    # ---- Final "done" step: mark all steps complete ----
    if all(state["steps"].values()):
        state["completed_at"] = _now()
        state["current_step"] = "done"

    state["updated_at"] = _now()
    _save_state(state)

    # Return current progress state so the wizard can render accurate UI
    return _readiness(state, request)


@wizard_router.post("/reset")
@_gate
async def reset_onboarding(request: Request) -> dict[str, Any]:
    """Reset onboarding to a clean, fresh-install state."""
    _check_origin(request)
    payload = _parse_reset_request(await _read_json(request))
    state = _load_state()

    if state.get("completed_at") and not payload.confirm:
        raise HTTPException(
            status_code=409,
            detail="Onboarding already completed. Set confirm=true to force a reset.",
        )

    state = _fresh_state()
    _save_state(state)
    return {"ready": False, "reset": True, "first_run": True}


# ---------------------------------------------------------------------------
# Programmatic API endpoints (follow /v1/* auth rules)
# ---------------------------------------------------------------------------
@api_router.get("/step")
def onboarding_step(request: Request) -> JSONResponse:
    """Current step + saved state for programmatic clients."""
    state = _load_state()
    if state.get("completed_at"):
        raise HTTPException(status_code=404, detail="Onboarding complete")
    return JSONResponse({
        "step": state.get("current_step", "welcome"),
        "data": {
            "first_admin": state.get("first_admin"),
            "providers": state.get("providers"),
            "whatsapp": state.get("whatsapp"),
        },
        "status": "incomplete" if not state.get("completed_at") else "complete",
    })


@api_router.post("/complete")
async def onboarding_complete(payload: CompleteRequest) -> JSONResponse:
    """Save {step, data} and advance."""
    state = _load_state()
    allowed = {"environment", "dashboard", "ai_provider", "whatsapp", "complete"}
    if payload.step not in allowed:
        raise HTTPException(status_code=400, detail=f"unknown step {payload.step!r}")

    # Map programmatic step names to wizard step names
    step_map = {
        "environment": "welcome",
        "dashboard": "admin",  # dashboard setup ≈ admin creation
        "ai_provider": "providers",
        "whatsapp": "whatsapp",
        "complete": "done",
    }
    wizard_step = step_map.get(payload.step, payload.step)
    
    # Save data to appropriate state section
    if payload.step == "environment":
        pass  # no data to save
    elif payload.step == "dashboard":
        if "email" in payload.data:
            state["first_admin"]["email"] = payload.data["email"]
            state["first_admin"]["name"] = payload.data.get("name", "")
    elif payload.step == "ai_provider":
        state["providers"]["ollama_url"] = payload.data.get("ollama_url")
        state["providers"]["default_model"] = payload.data.get("default_model")
    elif payload.step == "whatsapp":
        state["whatsapp"]["device_jid"] = payload.data.get("device_jid")
        state["whatsapp"]["status"] = payload.data.get("status", "linked")

    state["updated_at"] = _now()
    _complete_step(state, wizard_step)
    
    if payload.step == "complete":
        _mark_completed(state)

    _save_state(state)
    return JSONResponse({"ok": True, "step": payload.step})


@api_router.get("/check_ready")
def onboarding_check_ready() -> JSONResponse:
    """Final readiness screen payload (programmatic)."""
    install_status, missing = _probe_install_status()
    dashboard_status, _ = _probe_dashboard_status()
    ai_status, ai_missing = _probe_ai_provider_status()
    wp_status, wp_missing = _probe_whatsapp_status()

    all_missing = sorted(set(missing) | set(ai_missing) | set(wp_missing))
    return JSONResponse({
        "install_status": install_status,
        "dashboard_status": dashboard_status,
        "ai_provider_status": ai_status,
        "whatsapp_status": wp_status,
        "missing_items": all_missing,
    })


@api_router.post("/reset")
def onboarding_reset(request: Request) -> JSONResponse:
    """Reset onboarding state (requires API key)."""
    if request.headers.get("X-API-Key") != os.environ.get("ELARA_API_KEY", ""):
        raise HTTPException(status_code=401, detail="Unauthorized")
    _save_state(_fresh_state())
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Read-only probes (programmatic readiness checks)
# ---------------------------------------------------------------------------
def _probe_install_status() -> tuple[str, list[str]]:
    missing: list[str] = []
    import socket

    ok = False
    for host in ("127.0.0.1", "localhost"):
        try:
            with socket.create_connection((host, int(os.environ.get("ELARA_PORT", "8000"))), timeout=2):
                ok = True
                break
        except OSError:
            continue
    if not ok:
        missing.append("server not listening")

    data_dir = _state_path().parent
    if not data_dir.is_dir():
        missing.append("data directory missing")
    else:
        for fname in ("memories.json", "elara.db"):
            if not (data_dir / fname).is_file():
                missing.append(f"missing {fname}")
    status = "ok" if not missing else "incomplete"
    return status, missing


def _probe_dashboard_status() -> tuple[str, list[str]]:
    missing: list[str] = []
    import socket
    ok = False
    for host in ("127.0.0.1", "localhost"):
        try:
            with socket.create_connection(
                (host, int(os.environ.get("ELARA_PORT", "8000"))), timeout=2
            ):
                ok = True
                break
        except OSError:
            continue
    if not ok:
        missing.append("dashboard not reachable")
    ui_dir = Path(
        os.path.normpath(
            os.path.join(
                os.path.dirname(__file__), "..", "..", "..", "ui"
            )
        )
    )
    if not ui_dir.is_dir():
        missing.append("ui directory missing")
    status = "ok" if not missing else "not_started"
    return status, missing


def _probe_ai_provider_status() -> tuple[str, list[str]]:
    missing: list[str] = []
    provider = os.environ.get("ELARA_DEFAULT_PROVIDER", "freellm").lower()
    base_url = os.environ.get("ELARA_FREE_LLM_BASE_URL", "").strip()
    installed = provider in {"freellm", "ollama", "gemini"}
    configured = bool(base_url) or provider == "ollama"
    if configured:
        status = "ok"
    elif provider == "freellm":
        status = "not_configured"
        missing.append("FreeLLMAPI base_url unset")
    else:
        status = "unknown"
    return status, missing


def _probe_whatsapp_status() -> tuple[str, list[str]]:
    from elara.channels.whatsapp.config import WhatsAppSettings

    settings = WhatsAppSettings.from_environment()
    session_db = settings.session_db
    state: str = "not_setup"
    if os.path.exists(session_db):
        try:
            con = sqlite3.connect(session_db)
            row = con.execute(
                "SELECT value FROM meta WHERE k='device_jid' OR k='status'",
                ()
            ).fetchone()
            con.close()
            state = "linked"
        except Exception:
            state = "error"
    return state, []


# ---------------------------------------------------------------------------
# WhatsApp onboarding sub-router (reuses neonize worker)
# ---------------------------------------------------------------------------
class _WhatsAppOnboardingState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.status: str = "not_started"
        self.qr_data: Optional[str] = None
        self.qr_token: Optional[str] = None
        self.last_qr_updated: float = 0.0

    def reset_qr(self) -> None:
        with self._lock:
            self.qr_data = None
            self.qr_token = None
            self.last_qr_updated = 0.0

    def consume_qr(self) -> tuple[Optional[str], Optional[str]]:
        with self._lock:
            token = self.qr_token
            data = self.qr_data
            self.qr_data = None
            self.qr_token = None
            self.last_qr_updated = 0.0
            return data, token


_wa_onboarding = _WhatsAppOnboardingState()


def _wa_settings():
    from elara.channels.whatsapp.config import WhatsAppSettings
    return WhatsAppSettings.from_environment()


def _wa_worker_base() -> str:
    s = _wa_settings()
    return f"http://{s.worker_host}:{s.worker_port}"


def _wa_worker_token() -> str:
    return _wa_settings().access_token


def _wa_worker_headers(token: Optional[str] = None) -> dict[str, str]:
    tok = token or _wa_worker_token()
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def _read_session_meta(session_db: Path) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if not session_db.exists():
        return meta

    try:
        con = sqlite3.connect(str(session_db))
        con.row_factory = sqlite3.Row
        try:
            cols = [r[1] for r in con.execute("PRAGMA table_info(meta)").fetchall()]
            if "k" in cols and "value" in cols:
                for row in con.execute("SELECT k, value FROM meta"):
                    meta[row["k"]] = row["value"]
        finally:
            con.close()
    except Exception:
        pass

    try:
        con = sqlite3.connect(str(session_db))
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute("SELECT * FROM whatsmeow_device LIMIT 1").fetchall()
            if rows:
                jid = rows[0].get("jid")
                if jid:
                    meta["device_jid"] = str(jid)
        finally:
            con.close()
    except Exception:
        pass

    return meta


async def _wa_worker_get_json(path: str, token: Optional[str] = None) -> tuple[int, Any]:
    headers = _wa_worker_headers(token)
    timeout = aiohttp.ClientTimeout(total=5)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(f"{_wa_worker_base()}{path}", headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return 200, data
                body = await resp.text()
                try:
                    return resp.status, json.loads(body)
                except Exception:
                    return resp.status, {"raw": body}
    except Exception as exc:
        logger.warning("Worker GET %s failed: %s", path, exc)
        return 502, {"error": "worker_unavailable"}


async def _wa_worker_post_json(path: str, payload: Optional[dict] = None, token: Optional[str] = None) -> tuple[int, Any]:
    headers = _wa_worker_headers(token)
    timeout = aiohttp.ClientTimeout(total=5)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                f"{_wa_worker_base()}{path}", headers=headers, json=payload or {}
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return 200, data
                body = await resp.text()
                try:
                    return resp.status, json.loads(body)
                except Exception:
                    return resp.status, {"raw": body}
    except Exception as exc:
        logger.warning("Worker POST %s failed: %s", path, exc)
        return 502, {"error": "worker_unavailable"}


async def _wa_worker_connected() -> bool:
    try:
        _, data = await _wa_worker_get_json("/health")
        return bool(data.get("connected", False))
    except Exception:
        return False


async def _wa_worker_qr_raw() -> Optional[str]:
    """Get the raw pairing string from the worker, with retry."""
    from aiohttp import ClientTimeout
    for attempt in range(30):
        try:
            code, data = await _wa_worker_get_json("/qr/raw")
            if code == 200 and isinstance(data, dict):
                raw = data.get("qr_raw")
                if raw:
                    return raw
        except Exception:
            pass
        # Wait with small jitter
        await asyncio.sleep(1.0 + (attempt % 3) * 0.5)
    return None


async def _wa_derive_status() -> dict[str, Any]:
    session_db = _wa_settings().session_db
    meta = _read_session_meta(session_db)

    device_jid = meta.get("device_jid")
    db_status = str(meta.get("status", "")).strip().lower()
    db_error = str(meta.get("error", "")).strip()
    worker_connected = False
    qr_raw = None

    try:
        worker_connected = await _wa_worker_connected()
        qr_raw = await _wa_worker_qr_raw()
    except Exception:
        worker_connected = False

    if db_error:
        return {"state": "error", "device_jid": device_jid, "error_detail": db_error}

    if device_jid:
        if worker_connected:
            return {"state": "linked", "device_jid": device_jid, "error_detail": ""}
        return {
            "state": "error",
            "device_jid": device_jid,
            "error_detail": "session present but worker not connected",
        }

    if worker_connected:
        if qr_raw:
            return {"state": "waiting", "device_jid": None, "error_detail": ""}
        return {"state": "not_started", "device_jid": None, "error_detail": ""}

    if worker_connected is False and not db_status:
        return {"state": "error", "device_jid": None, "error_detail": "worker unreachable"}
    return {"state": db_status or "not_started", "device_jid": None, "error_detail": ""}


def _render_png_data_url(raw: str) -> str:
    qr = qrcode.make(raw)
    buf = io.BytesIO()
    qr.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


@wizard_router.get("/whatsapp/status")
async def whatsapp_onboarding_status(request: Request) -> JSONResponse:
    try:
        state = await _wa_derive_status()
    except Exception as exc:
        logger.warning("status endpoint internal error: %s", exc)
        return JSONResponse(
            {"state": "error", "device_jid": None, "error_detail": "unavailable"},
            status_code=500,
        )
    return JSONResponse({
        "state": state["state"],
        "device_jid": state["device_jid"],
        "error_detail": state["error_detail"],
    })


@wizard_router.get("/whatsapp/qr")
async def whatsapp_onboarding_qr(request: Request) -> JSONResponse:
    # Try cached QR first
    data, token = _wa_onboarding.consume_qr()
    if data:
        return JSONResponse({"qr": data, "polling_id": token or ""})

    # No cache - fetch fresh from worker
    worker_raw = await _wa_worker_qr_raw()
    if not worker_raw:
        # Check if QR is just not ready yet (worker connected but no QR)
        code, _ = await _wa_worker_get_json("/qr/raw")
        if code == 404:
            return JSONResponse(
                {"error": "No QR available", "state": "waiting"}, status_code=404
            )
        return JSONResponse(
            {"error": "QR unavailable", "state": "waiting"}, status_code=503
        )

    try:
        png_data_url = _render_png_data_url(worker_raw)
    except Exception as exc:
        logger.warning("QR render failed: %s", exc)
        return JSONResponse(
            {"error": "QR render failed", "state": "waiting"}, status_code=500
        )

    token = secrets.token_urlsafe(8)
    with _wa_onboarding._lock:
        _wa_onboarding.qr_data = png_data_url
        _wa_onboarding.qr_token = token
        _wa_onboarding.last_qr_updated = datetime.now(timezone.utc).timestamp()

    return JSONResponse({"qr": png_data_url, "polling_id": token})


@wizard_router.post("/whatsapp/retry")
async def whatsapp_onboarding_retry() -> JSONResponse:
    token = _wa_worker_token()
    if not token:
        return JSONResponse(
            {"state": "error", "error_detail": "worker not configured"}, status_code=500
        )

    code, body = await _wa_worker_post_json("/pair")
    if code != 200:
        detail = body.get("error", "unknown") if isinstance(body, dict) else "unknown"
        return JSONResponse(
            {"state": "error", "error_detail": detail}, status_code=code
        )

    _wa_onboarding.reset_qr()
    with _wa_onboarding._lock:
        _wa_onboarding.status = "waiting"

    return JSONResponse({"state": "waiting"})


@wizard_router.post("/whatsapp/disconnect")
async def whatsapp_onboarding_disconnect() -> JSONResponse:
    session_db = _wa_settings().session_db
    try:
        con = sqlite3.connect(str(session_db))
        try:
            con.execute("DELETE FROM whatsmeow_device")
            con.commit()
        finally:
            con.close()
    except Exception as exc:
        logger.warning("Failed to clear session device rows: %s", exc)

    _, _ = await _wa_worker_post_json("/onboarding/clear_qr")

    _wa_onboarding.reset_qr()
    with _wa_onboarding._lock:
        _wa_onboarding.status = "not_started"

    return JSONResponse({"state": "not_started", "device_jid": None})


@wizard_router.post("/whatsapp/resume")
async def whatsapp_onboarding_resume() -> JSONResponse:
    state = await _wa_derive_status()
    if state["state"] == "linked":
        return JSONResponse(
            {"state": "linked", "device_jid": state["device_jid"], "error_detail": ""}
        )

    if state["state"] in ("waiting", "error", "not_started"):
        token = _wa_worker_token()
        if token:
            code, body = await _wa_worker_post_json("/pair")
            if code == 200:
                _wa_onboarding.reset_qr()
                return JSONResponse({"state": "waiting"})
        return JSONResponse(
            {"state": "error", "error_detail": "pairing failed"}, status_code=500
        )

    return JSONResponse(
        {"state": state["state"], "device_jid": state["device_jid"], "error_detail": state["error_detail"]}
    )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------
def register_onboarding_routes(app: FastAPI) -> None:
    """Register all onboarding routes:
    - GET  /onboarding/                     wizard page (public on localhost)
    - GET  /onboarding/check_ready          readiness summary (public on localhost)
    - POST /onboarding/complete             finish setup (public on localhost)
    - POST /onboarding/reset                reset state (public on localhost)
    - GET  /onboarding/whatsapp/status      WhatsApp state
    - GET  /onboarding/whatsapp/qr          WhatsApp QR code
    - POST /onboarding/whatsapp/retry       restart pairing
    - POST /onboarding/whatsapp/disconnect  clear session
    - POST /onboarding/whatsapp/resume      resume flow
    - GET  /v1/onboarding/step              programmatic step
    - POST /v1/onboarding/complete          programmatic complete
    - GET  /v1/onboarding/check_ready       programmatic readiness
    - POST /v1/onboarding/reset             programmatic reset (API key required)
    """
    app.include_router(wizard_router)
    app.include_router(api_router, prefix="/v1")


# ---------------------------------------------------------------------------
# Wizard template (inline fallback if template file missing)
# ---------------------------------------------------------------------------
_WIZARD_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ELARA First-Run Setup</title>
<style>
:root {
  --bg:#0b0f14; --panel:#141b26; --panel-2:#1c2636;
  --ink:#e6edf3; --muted:#8b98a9; --accent:#3b82f6;
  --ok:#10b981; --warn:#f59e0b; --err:#ef4444;
  --border:#2a3a4f; --radius:10px;
}
* { box-sizing:border-box; }
body { margin:0; font-family:"Segoe UI",system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--ink); min-height:100vh; }
.app { max-width:720px; margin:0 auto; padding:24px 16px 64px; }
header.top { display:flex; align-items:center; gap:12px; margin-bottom:20px; }
.logo { font-size:22px; font-weight:800; letter-spacing:.5px; }
.logo span { color:var(--accent); }
.badge { font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:1px; }
.card { background:var(--panel); border:1px solid var(--border); border-radius:var(--radius); padding:20px; margin-bottom:16px; }
h1 { font-size:22px; margin:0 0 6px; }
h2 { font-size:16px; margin:0 0 10px; }
p { color:var(--muted); font-size:14px; line-height:1.5; margin:0 0 12px; }
.step { display:none; }
.step.active { display:block; }
.step .step-num {
  display:inline-flex; align-items:center; justify-content:center;
  width:28px; height:28px; border-radius:50%; background:var(--panel-2); color:var(--muted);
  font-size:12px; font-weight:700; margin-right:8px; margin-bottom:8px;
}
.step.active .step-num { background:var(--accent); color:#fff; }
.step-title { font-weight:700; font-size:15px; margin-bottom:8px; }
.grid { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
@media (max-width:600px) { .grid { grid-template-columns:1fr; } }
.field { display:flex; flex-direction:column; gap:6px; }
.field.wide { grid-column:1 / -1; }
label { font-size:13px; color:var(--muted); font-weight:600; }
input, select {
  background:var(--panel-2); border:1px solid var(--border); color:var(--ink);
  border-radius:8px; padding:10px 12px; font-size:14px; font-family:inherit;
}
input:focus, select:focus { outline:2px solid var(--accent); border-color:var(--accent); }
.row { display:flex; gap:10px; align-items:center; margin-top:12px; flex-wrap:wrap; }
.btn {
  background:var(--accent); color:#fff; border:none; border-radius:8px;
  padding:11px 18px; font-size:14px; font-weight:700; cursor:pointer; font-family:inherit;
}
.btn:hover { filter:brightness(1.08); }
.btn.secondary { background:var(--panel-2); color:var(--ink); border:1px solid var(--border); }
.btn.danger { background:var(--err); }
.btn:disabled { opacity:.5; cursor:not-allowed; }
.msg {
  padding:10px 12px; border-radius:8px; font-size:13px; margin-bottom:12px; display:none;
}
.msg.show { display:block; }
.msg.error { background:#2a1414; color:#f87171; border:1px solid #7f1d1d; }
.msg.ok { background:#0f2a1a; color:#6ee7b7; border:1px solid #166534; }
.progress { display:flex; gap:8px; margin-bottom:18px; flex-wrap:wrap; }
.progress .dot {
  flex:1; text-align:center; font-size:12px; color:var(--muted); padding:6px 8px;
  border-radius:6px; font-weight:600;
}
.progress .dot.done { background:#0f2a1a; color:#6ee7b7; }
.progress .dot.active { background:var(--panel-2); border:1px solid var(--border); color:var(--ink); }
.status-banner { display:none; margin-bottom:14px; border-radius:8px; padding:12px 14px; font-size:14px; }
.status-banner.show { display:block; }
.status-banner.info { background:#0f2133; border:1px solid #2a4a7a; color:#93c5fd; }
.status-banner.warn { background:#2a140a; border:1px solid #7f2a12; color:#fca5a5; }
.status-banner.ok { background:#0f2a1a; border:1px solid #166534; color:#6ee7b7; }
.summary { font-size:13px; color:var(--muted); }
.summary b { color:var(--ink); }
footer { text-align:center; color:var(--muted); font-size:12px; margin-top:28px; }
</style>
</head>
<body>
<div class="app">
  <header class="top">
    <div class="logo">ELARA <span>·</span></div>
    <span class="badge">first-run setup</span>
  </header>

  <div class="status-banner" id="statusBanner"></div>

  <div class="progress" id="progress"></div>

  <div class="card">
    <div class="step active" data-step="welcome">
      <h1>Welcome to ELARA</h1>
      <p>This is your first run. Complete the setup below to get your personal AI assistant running on your machine.</p>
      <div class="row">
        <button class="btn" id="nextWelcome">Get started</button>
      </div>
    </div>

    <div class="step" data-step="admin">
      <div class="step-num">1</div>
      <div class="step-title">First admin account</div>
      <p>Create the account that will own this ELARA instance. You'll use it to sign in later.</p>
      <div class="msg" id="adminMsg"></div>
      <div class="grid">
        <div class="field">
          <label for="adminEmail">Email</label>
          <input id="adminEmail" type="email" autocomplete="email" placeholder="you@example.com" />
        </div>
        <div class="field">
          <label for="adminPassword">Password</label>
          <input id="adminPassword" type="password" autocomplete="new-password" placeholder="At least 6 characters" />
        </div>
      </div>
      <div class="grid">
        <div class="field">
          <label for="adminName">Display name</label>
          <input id="adminName" type="text" maxlength="200" placeholder="Optional" />
        </div>
        <div class="field">
          <label for="adminRole">Role</label>
          <select id="adminRole">
            <option value="admin">admin</option>
            <option value="editor">editor</option>
            <option value="viewer">viewer</option>
          </select>
        </div>
      </div>
      <div class="row">
        <button class="btn" id="prevAdmin">Back</button>
        <button class="btn" id="nextAdmin">Continue</button>
      </div>
    </div>

    <div class="step" data-step="providers">
      <div class="step-num">2</div>
      <div class="step-title">LLM providers (optional)</div>
      <p>ELARA works out of the box with a local Ollama model. Add your own provider keys here.</p>
      <div class="msg" id="providersMsg"></div>
      <div class="grid">
        <div class="field">
          <label for="ollamaUrl">Ollama URL</label>
          <input id="ollamaUrl" type="text" placeholder="http://127.0.0.1:11434" />
        </div>
        <div class="field">
          <label for="defaultModel">Default model</label>
          <input id="defaultModel" type="text" placeholder="llama3.3:latest" />
        </div>
      </div>
      <div class="row">
        <button class="btn secondary" id="prevProviders">Back</button>
        <button class="btn" id="nextProviders">Continue</button>
      </div>
    </div>

    <div class="step" data-step="whatsapp">
      <div class="step-num">3</div>
      <div class="step-title">WhatsApp Link (recommended)</div>
      <p>Scan the QR code with WhatsApp on your phone to enable messaging. You can skip this and use the dashboard directly.</p>
      <div class="msg" id="waMsg"></div>
      <div class="qr" style="background:var(--panel-2); border:1px solid var(--border); border-radius:10px; padding:14px; text-align:center; margin-bottom:12px;">
        <div id="qr-status"><span style="display:inline-block; padding:3px 9px; border-radius:999px; font-size:12px; font-weight:600; background:#1e293b; color:#9aa7b4;">Not paired</span></div>
        <div id="qr-image" style="margin-top:12px;"></div>
        <div class="row" style="margin-top:12px; justify-content:center;">
          <button class="btn secondary" id="waRefresh">Refresh QR</button>
          <button class="btn" id="waRetry">Retry pairing</button>
        </div>
      </div>
      <div class="row">
        <button class="btn secondary" id="prevWA">Back</button>
        <button class="btn secondary" id="nextWA">Skip (dashboard only)</button>
      </div>
    </div>

    <div class="step" data-step="done">
      <div class="step-num">4</div>
      <div class="step-title">All set</div>
      <p>Onboarding is complete. Your first admin account is ready.</p>
      <div class="summary" id="doneSummary"></div>
      <div class="row">
        <button class="btn" id="openDash">Open Dashboard</button>
        <button class="btn secondary" id="resetNow">Start over</button>
      </div>
    </div>
  </div>

  <footer>
    The onboarding wizard is localhost-only. It is only reachable while the server binds to 127.0.0.1 (ELARA_HOST=127.0.0.1).
  </footer>
</div>

<script>
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const steps = () => Array.from(document.querySelectorAll(".step"));
  const showStep = (i) => {
    steps().forEach((s, idx) => s.classList.toggle("active", idx === i));
    renderProgress();
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  function renderProgress() {
    const els = [];
    steps().forEach((s, idx) => {
      const dot = document.createElement("span");
      dot.className = "dot" + (s.classList.contains("active") ? " active" : (idx === steps().length - 1 ? " done" : ""));
      dot.textContent = idx === 0 ? "Welcome" : (idx === 4 ? "Done" : "Step " + (idx + 1));
      els.push(dot);
    });
    const bar = document.getElementById("progress");
    while (bar.firstChild) bar.removeChild(bar.firstChild);
    els.forEach((e) => bar.appendChild(e));
  }

  async function api(path, method = "GET", body) {
    const opt = { method, headers: { "Content-Type": "application/json" } };
    if (body !== undefined) opt.body = JSON.stringify(body);
    const res = await fetch(path, opt);
    const text = await res.text();
    let data;
    try { data = text ? JSON.parse(text) : {}; } catch { data = text; }
    if (!res.ok) {
      const msg = data?.detail || data?.error || "Request failed";
      const el = document.getElementById(
        method === "POST" && body?.email ? "adminMsg" :
        method === "POST" && body?.ollamaUrl ? "providersMsg" :
        "statusBanner"
      );
      if (el) { el.className = "msg show error"; el.textContent = typeof msg === "string" ? msg : JSON.stringify(msg); }
      throw new Error(msg);
    }
    return data;
  }

  async function loadReady() {
    try {
      const data = await api("/onboarding/check_ready");
      const b = document.getElementById("statusBanner");
      if (data.ready) {
        b.className = "status-banner show ok";
        b.textContent = "Onboarding is complete. You can close this window.";
      } else {
        b.className = "status-banner show info";
        const parts = [];
        if (data.first_run) parts.push("This is a fresh install — complete the setup below.");
        if (data.why_not_ready) parts.push(data.why_not_ready);
        b.textContent = parts.join(" ");
      }
    } catch (e) {
      const b = document.getElementById("statusBanner");
      b.className = "status-banner show warn";
      b.textContent = "Could not reach the onboarding service.";
    }
  }

  let stepIndex = 0;
  steps().forEach((s, i) => {
    s.addEventListener("click", (e) => { if (e.target.tagName !== "BUTTON") showStep(i); })
  });

  document.getElementById("nextWelcome").addEventListener("click", () => showStep(1));
  document.getElementById("prevAdmin").addEventListener("click", () => showStep(0));
  document.getElementById("nextAdmin").addEventListener("click", async () => {
    const email = $("#adminEmail").value.trim();
    const password = $("#adminPassword").value;
    const name = $("#adminName").value.trim();
    const role = $("#adminRole").value;
    const msg = $("#adminMsg");
    msg.className = "msg";
    if (!email || !password) { msg.textContent = "Email and password are required."; msg.className = "msg show error"; return; }
    if (password.length < 6) { msg.textContent = "Password must be at least 6 characters."; msg.className = "msg show error"; return; }
    try {
      await api("/onboarding/complete", "POST", { email, password, name, role });
      showStep(2);
    } catch (e) { /* error shown by api */ }
  });
  document.getElementById("prevProviders").addEventListener("click", () => showStep(1));
  document.getElementById("nextProviders").addEventListener("click", async () => {
    const ollama = $("#ollamaUrl").value.trim();
    const model = $("#defaultModel").value.trim();
    const payload = {};
    if (ollama) payload.ollama_url = ollama;
    if (model) payload.default_model = model;
    const msg = $("#providersMsg");
    msg.className = "msg";
    try {
      await api("/onboarding/complete", "POST", { providers: payload });
      showStep(3);
    } catch (e) { /* error shown by api */ }
  });

  // WhatsApp step
  let waPolling = false;
  let waPollId = "";

  async function loadWA() {
    if (waPolling) return;
    waPolling = true;
    try {
      const data = await api("/onboarding/whatsapp/status");
      renderWA(data);
      if (data.state === "waiting") {
        startWAPoll();
      }
    } catch (e) {
      renderWA({ state: "error", error_detail: "Could not reach WhatsApp service" });
    } finally {
      waPolling = false;
    }
  }

  function renderWA(data) {
    const statusEl = $("#qr-status");
    const imgEl = $("#qr-image");
    if (data.state === "linked") {
      statusEl.innerHTML = '<span style="display:inline-block;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:600;background:#0f3d2e;color:#6ee7b7;">Linked ✓</span>';
      imgEl.innerHTML = "";
    } else if (data.state === "waiting" && data.qr) {
      statusEl.innerHTML = '<span style="display:inline-block;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:600;background:#3c2c0a;color:#fbbf24;">Waiting for scan…</span>';
      imgEl.innerHTML = '<img src="' + data.qr + '" style="max-width:220px;max-height:220px;">';
    } else if (data.state === "error") {
      statusEl.innerHTML = '<span style="display:inline-block;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:600;background:#3a1418;color:#f87171;">Error: ' + (data.error_detail || "unknown") + '</span>';
      imgEl.innerHTML = "";
    } else {
      statusEl.innerHTML = '<span style="display:inline-block;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:600;background:#1e293b;color:#9aa7b4;">Not paired</span>';
      imgEl.innerHTML = "";
    }
  }

  function startWAPoll() {
    const poll = async () => {
      try {
        const res = await fetch("/onboarding/whatsapp/qr");
        if (res.ok) {
          const data = await res.json();
          if (data.qr) {
            const b = $("#waMsg");
            b.className = "msg show ok";
            b.textContent = "QR ready — scan with WhatsApp";
            renderWA({ state: "waiting", qr: data.qr });
            waPollId = data.polling_id || "";
            setTimeout(poll, 3000);
            return;
          }
        }
      } catch (e) { /* ignore */ }
      // If no QR, check status
      try {
        const data = await api("/onboarding/whatsapp/status");
        if (data.state === "linked") {
          renderWA(data);
          const b = $("#waMsg");
          b.className = "msg show ok";
          b.textContent = "WhatsApp linked successfully!";
        } else if (data.state === "error") {
          renderWA(data);
          const b = $("#waMsg");
          b.className = "msg show error";
          b.textContent = "Error: " + (data.error_detail || "unknown");
        } else {
          setTimeout(poll, 3000);
        }
      } catch (e) {
        setTimeout(poll, 3000);
      }
    };
    poll();
  }

  $("#waRefresh").addEventListener("click", async () => {
    try {
      const res = await fetch("/onboarding/whatsapp/qr");
      if (res.ok) {
        const data = await res.json();
        if (data.qr) renderWA({ state: "waiting", qr: data.qr });
      }
    } catch (e) { /* ignore */ }
  });

  $("#waRetry").addEventListener("click", async () => {
    try {
      const data = await api("/onboarding/whatsapp/retry", "POST");
      renderWA(data);
      startWAPoll();
    } catch (e) { /* error shown by api */ }
  });

  document.getElementById("prevWA").addEventListener("click", () => showStep(2));
  document.getElementById("nextWA").addEventListener("click", () => showStep(4));

  document.getElementById("openDash").addEventListener("click", () => {
    window.open("http://127.0.0.1:8000/ui/", "_blank");
  });
  document.getElementById("resetNow").addEventListener("click", async () => {
    if (!confirm("Reset onboarding and start over?")) return;
    try {
      await api("/onboarding/reset", "POST", { confirm: true });
      location.reload();
    } catch (e) { /* error shown by api */ }
  });

  loadReady();
  showStep(0);
})();
</script>
</body>
</html>
"""


def _write_wizard_template() -> Path:
    """Ensure the wizard template file exists (used by onboarding_page)."""
    template_dir = Path(__file__).resolve().parent / "templates"
    template_dir.mkdir(parents=True, exist_ok=True)
    template_path = template_dir / "onboarding.html"
    if not template_path.exists():
        template_path.write_text(_WIZARD_TEMPLATE, encoding="utf-8")
    return template_path


# Ensure template exists at import time
_write_wizard_template()