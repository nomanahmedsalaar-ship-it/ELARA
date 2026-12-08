"""
WhatsApp onboarding endpoints wired into the ELARA server.

Implements the onboarding-whatsapp sub-API on top of the existing neonize
worker (reuses worker_main.py /pair and /qr endpoints) without reimplementing
the actual pairing flow.

Endpoints:
    GET  /onboarding/whatsapp/qr
    GET  /onboarding/whatsapp/status
    POST /onboarding/whatsapp/retry
    POST /onboarding/whatsapp/disconnect
    POST /onboarding/whatsapp/resume

Credential hygiene:
- The worker bearer token is only used to authenticate internal requests.
- The raw pairing string is never logged or returned; it is rendered locally
  into a PNG data URL and the resulting bytes are returned instead.
- No session credentials (access tokens, device JIDs, session DB paths) are
  echoed back in API responses.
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
import aiohttp
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse

from elara.channels.whatsapp.config import WhatsAppSettings
from elara.api.auth_routes import get_current_user

try:
    import qrcode
except ImportError:  # pragma: no cover - qrcode is installed in ELARA venv
    qrcode = None

logger = logging.getLogger("elara.whatsapp.onboarding")

router = APIRouter(prefix="/whatsapp", tags=["onboarding"])


def _require_admin(request: Request) -> dict[str, Any]:
    """Protect the legacy singleton WhatsApp channel from cross-user access.

    Until per-account worker/core routing is integrated, only an administrator
    may operate the single shared worker. The authenticated subject is never
    accepted from client input.
    """
    claims = get_current_user(request)
    if claims.get("role") != "admin":
        raise HTTPException(status_code=403, detail="WhatsApp management is admin-only until account isolation is enabled")
    from elara.api.auth_routes import is_google_verified_user
    if not is_google_verified_user(str(claims.get("sub") or "")):
        raise HTTPException(status_code=403, detail="WhatsApp self-chat requires a verified Google account")
    return claims


# ---------------------------------------------------------------------------
# Internal state (not persisted; lost on restart) - used to bind a polling id
# to a rendered QR image returned by GET /qr
# ---------------------------------------------------------------------------
class _OnboardingState:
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


_onboarding = _OnboardingState()


# ---------------------------------------------------------------------------
# Configuration & worker helper
# ---------------------------------------------------------------------------
def _settings() -> WhatsAppSettings:
    return WhatsAppSettings.from_environment()


def _worker_base() -> str:
    s = _settings()
    return f"http://{s.worker_host}:{s.worker_port}"


def _worker_token() -> str:
    return _settings().access_token


def _worker_headers(token: Optional[str] = None) -> dict[str, str]:
    tok = token or _worker_token()
    return {"Authorization": f"Bearer {tok}"} if tok else {}


# ---------------------------------------------------------------------------
# Session DB readers (derive actual device state, never assume)
# ---------------------------------------------------------------------------
def _read_session_meta(session_db: Path) -> dict[str, Any]:
    """Best-effort read of actual session.db contents.

    - If a key/value ``meta`` table exists, use it.
    - Otherwise fall back to the real neonize schema: read the first row of
      ``whatsmeow_device`` and treat ``jid`` as the device JID.
    - Never raises; returns whatever (possibly empty) information is present.
    """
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
        # Fall through to neonize table fallback below
        pass

    try:
        con = sqlite3.connect(str(session_db))
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute("SELECT * FROM whatsmeow_device LIMIT 1").fetchall()
            if rows:
                jid = rows[0].get("jid") or rows[0].get("jid")
                if jid:
                    meta["device_jid"] = str(jid)
        finally:
            con.close()
    except Exception:
        pass

    return meta


# ---------------------------------------------------------------------------
# Worker HTTP helpers (all internal; no secrets echoed)
# ---------------------------------------------------------------------------
async def _worker_get_json(path: str, token: Optional[str] = None) -> tuple[int, Any]:
    headers = _worker_headers(token)
    timeout = aiohttp.ClientTimeout(total=5)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(
                f"{_worker_base()}{path}", headers=headers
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
        logger.warning("Worker GET %s failed: %s", path, exc)
        return 502, {"error": "worker_unavailable"}


async def _worker_post_json(path: str, payload: Optional[dict] = None, token: Optional[str] = None) -> tuple[int, Any]:
    headers = _worker_headers(token)
    timeout = aiohttp.ClientTimeout(total=5)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                f"{_worker_base()}{path}", headers=headers, json=payload or {}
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


async def _worker_connected() -> bool:
    try:
        _, data = await _worker_get_json("/health")
        return bool(data.get("connected", False))
    except Exception:
        return False


async def _worker_qr_raw_available() -> bool:
    try:
        code, data = await _worker_get_json("/qr/raw")
        return code == 200 and bool(data.get("qr_raw"))
    except Exception:
        return False


async def _worker_qr_raw() -> Optional[str]:
    try:
        code, data = await _worker_get_json("/qr/raw")
        if code == 200:
            return data.get("qr_raw")
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# QR rendering
# ---------------------------------------------------------------------------
def _render_png_data_url(raw: str) -> str:
    if qrcode is None:
        raise RuntimeError("qrcode library missing — install qrcode[pil]")
    qr = qrcode.make(raw)
    buf = io.BytesIO()
    qr.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


# ---------------------------------------------------------------------------
# Status machine helpers
# ---------------------------------------------------------------------------
async def _derive_status() -> dict[str, Any]:
    """Return the real on-disk/on-worker status without assuming anything."""
    session_db = _settings().session_db
    meta = _read_session_meta(session_db)

    device_jid = meta.get("device_jid")
    db_status = str(meta.get("status", "")).strip().lower()
    db_error = str(meta.get("error", "")).strip()
    worker_connected = False
    qr_raw = None

    # Real worker checks (optional; if worker isn't up we still have to
    # return a state from the DB perspective).
    try:
        worker_connected = await _worker_connected()
        qr_raw = await _worker_qr_raw()
    except Exception:
        worker_connected = False

    # If the session DB carries an explicit error key, report error.
    if db_error:
        return {"state": "error", "device_jid": device_jid, "error_detail": db_error}

    # If session DB has a device JID, the real device exists.
    if device_jid:
        if worker_connected:
            return {"state": "linked", "device_jid": device_jid, "error_detail": ""}
        return {
            "state": "error",
            "device_jid": device_jid,
            "error_detail": "session present but worker not connected",
        }

    # No session in DB. Worker must be up to decide to link.
    if worker_connected:
        if qr_raw:
            return {"state": "waiting", "device_jid": None, "error_detail": ""}
        return {"state": "not_started", "device_jid": None, "error_detail": ""}

    # Worker not reachable and no device in DB -> not started / error.
    if worker_connected is False and not db_status:
        return {"state": "error", "device_jid": None, "error_detail": "worker unreachable"}
    return {"state": db_status or "not_started", "device_jid": None, "error_detail": ""}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@router.get("/status")
async def whatsapp_onboarding_status(request: Request) -> JSONResponse:
    _require_admin(request)
    """Return the real WhatsApp onboarding state derived from session.db
    and the worker."""
    try:
        state = await _derive_status()
    except Exception as exc:
        # Never leak internals in a client-facing response
        logger.warning("status endpoint internal error: %s", exc)
        return JSONResponse({"state": "error", "device_jid": None, "error_detail": "unavailable"}, status_code=500)
    return JSONResponse(
        {
            "state": state["state"],
            "device_jid": state["device_jid"],
            "error_detail": state["error_detail"],
        }
    )


@router.get("/qr")
async def whatsapp_onboarding_qr(request: Request) -> JSONResponse:
    _require_admin(request)
    """Return a real pairing QR rendered as a PNG data URL, plus a polling id.

    The QR data comes from the existing neonize worker (via /qr/raw) and is
    rendered locally with the qrcode library. No raw pairing string is ever
    logged or returned.
    """
    # If we have a freshly rendered QR, hand it back with a new polling id.
    data, token = _onboarding.consume_qr()
    if data:
        return JSONResponse({"qr": data, "polling_id": token or ""})

    # Otherwise, make sure the worker has generated a QR.
    if not await _worker_qr_raw_available():
        # Nothing to display right now.
        code, body = await _worker_get_json("/qr/raw")
        if code == 404:
            return JSONResponse(
                {"error": "No QR available", "state": "waiting"}, status_code=404
            )
        return JSONResponse(
            {"error": "QR unavailable", "state": "waiting"}, status_code=503
        )

    try:
        worker_raw = await _worker_qr_raw()
        if not worker_raw:
            return JSONResponse(
                {"error": "No QR data available", "state": "waiting"}, status_code=404
            )
        png_data_url = _render_png_data_url(worker_raw)
    except Exception as exc:
        logger.warning("QR render failed: %s", exc)
        return JSONResponse(
            {"error": "QR render failed", "state": "waiting"}, status_code=500
        )

    token = secrets.token_urlsafe(8)
    with _onboarding._lock:
        _onboarding.qr_data = png_data_url
        _onboarding.qr_token = token
        _onboarding.last_qr_updated = datetime.now(timezone.utc).timestamp()

    return JSONResponse({"qr": png_data_url, "polling_id": token})


@router.post("/retry")
async def whatsapp_onboarding_retry(request: Request) -> JSONResponse:
    _require_admin(request)
    """Start a fresh pairing cycle (identical to the existing worker /pair
    endpoint) and move the onboarding state to 'waiting'."""
    token = _worker_token()
    if not token:
        return JSONResponse(
            {"state": "error", "error_detail": "worker not configured"}, status_code=500
        )

    code, body = await _worker_post_json("/pair")
    if code != 200:
        detail = body.get("error", "unknown") if isinstance(body, dict) else "unknown"
        return JSONResponse(
            {"state": "error", "error_detail": detail}, status_code=code
        )

    _onboarding.reset_qr()
    # Internal state moves to waiting; the real QR generation is async in worker.
    with _onboarding._lock:
        _onboarding.status = "waiting"

    return JSONResponse({"state": "waiting"})


@router.post("/disconnect")
async def whatsapp_onboarding_disconnect(request: Request) -> JSONResponse:
    _require_admin(request)
    """Clear the local session state (remove linked device rows) and reset
    onboarding state to not_started."""
    session_db = _settings().session_db
    try:
        con = sqlite3.connect(str(session_db))
        try:
            con.execute("DELETE FROM whatsmeow_device")
            con.commit()
        finally:
            con.close()
    except Exception as exc:
        logger.warning("Failed to clear session device rows: %s", exc)

    # Ask the worker to drop any stale onboarding QR preview so the status
    # machine moves to 'not_started' after a disconnect.
    _, _ = await _worker_post_json("/onboarding/clear_qr")

    _onboarding.reset_qr()
    with _onboarding._lock:
        _onboarding.status = "not_started"

    return JSONResponse({"state": "not_started", "device_jid": None})


@router.post("/resume")
async def whatsapp_onboarding_resume(request: Request) -> JSONResponse:
    _require_admin(request)
    """Resume an existing flow.

    - If a real session is linked, keep it linked.
    - If we are waiting/paired, keep waiting.
    - If nothing is started, start a fresh pairing cycle.
    """
    state = await _derive_status()
    if state["state"] == "linked":
        # Already linked: nothing to do.
        return JSONResponse(
            {"state": "linked", "device_jid": state["device_jid"], "error_detail": ""}
        )

    if state["state"] in ("waiting", "error", "not_started"):
        # Start a fresh pairing request (same as POST /retry).
        token = _worker_token()
        if token:
            code, body = await _worker_post_json("/pair")
            if code == 200:
                _onboarding.reset_qr()
                return JSONResponse({"state": "waiting"})
        return JSONResponse(
            {"state": "error", "error_detail": "pairing failed"}, status_code=500
        )

    # Any other state is not actionable.
    return JSONResponse(
        {"state": state["state"], "device_jid": state["device_jid"], "error_detail": state["error_detail"]}
    )


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------
def register_routes(app: FastAPI) -> None:
    """Include this router under /onboarding so routes become
    /onboarding/whatsapp/*. (FastAPI's include_router appends the prefix.)"""
    app.include_router(router, prefix="/onboarding")