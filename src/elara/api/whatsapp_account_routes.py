"""Authenticated per-account WhatsApp controls (worker lifecycle and QR pairing)."""
from __future__ import annotations

import base64
import time
from typing import Any

import aiohttp
from fastapi import APIRouter, HTTPException, Request

from elara.api.auth_routes import get_current_user

router = APIRouter(prefix="/v1/whatsapp/account", tags=["whatsapp-account"])


def _service(request: Request):
    service = getattr(request.app.state, "whatsapp_account_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="WhatsApp account service is not ready")
    return service


def _owner(request: Request) -> str:
    claims = get_current_user(request)
    owner_id = str(claims.get("sub") or "").strip()
    if not owner_id:
        raise HTTPException(status_code=401, detail="Authenticated account required")
    from elara.api.auth_routes import is_google_verified_user
    if not is_google_verified_user(owner_id):
        raise HTTPException(status_code=403, detail="WhatsApp self-chat requires a verified Google account")
    return owner_id


async def _worker_request(supervisor, method: str, path: str) -> tuple[int, dict[str, Any]]:
    config = supervisor.worker.config
    timeout = aiohttp.ClientTimeout(total=10)
    headers = {"Authorization": f"Bearer {config.access_token}"}
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.request(method, f"http://{config.host}:{config.port}{path}", headers=headers) as response:
                try:
                    payload = await response.json()
                except Exception:
                    payload = {}
                return response.status, payload if isinstance(payload, dict) else {}
    except (aiohttp.ClientError, TimeoutError):
        raise HTTPException(status_code=503, detail="WhatsApp worker is not reachable")


@router.post("/start")
async def start_account(request: Request) -> dict[str, Any]:
    service = _service(request)
    owner_id = _owner(request)
    try:
        started = await service.start_for_user(owner_id)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not started:
        raise HTTPException(status_code=503, detail="WhatsApp worker could not start")
    return {"started": True, "status": service.status_for_user(owner_id)}


@router.get("/status")
async def account_status(request: Request) -> dict[str, Any]:
    service = _service(request)
    owner_id = _owner(request)
    status = service.status_for_user(owner_id)
    worker = status.get("worker") or {}
    if not worker.get("running"):
        return {
            **status,
            "connected": False,
            "pairing": False,
            "connection_state": "disconnected",
            "worker_reachable": False,
        }
    supervisor = service.worker_manager.get_or_create(owner_id)
    health_status, health = await _worker_request(supervisor, "GET", "/health")
    if health_status != 200:
        return {
            **status,
            "connected": False,
            "pairing": False,
            "connection_state": "worker_unreachable",
            "worker_reachable": False,
        }
    connected = bool(health.get("connected"))
    qr_ready = bool(health.get("qr_ready"))
    state = health.get("connection_state") or (
        "connected" if connected else "waiting_for_qr" if qr_ready else "connecting"
    )
    return {
        **status,
        "connected": connected,
        "pairing": qr_ready and not connected,
        "connection_state": state,
        "qr_ready": qr_ready,
        "worker_reachable": True,
        "worker_health": health,
    }


@router.post("/stop")
async def stop_account(request: Request) -> dict[str, bool]:
    service = _service(request)
    owner_id = _owner(request)
    stopped = await service.stop_for_user(owner_id)
    return {"stopped": bool(stopped)}


@router.get("/qr")
async def account_qr(request: Request) -> dict[str, Any]:
    service = _service(request)
    owner_id = _owner(request)
    supervisor = service.worker_manager.get_or_create(owner_id)
    if not supervisor.worker.is_running:
        raise HTTPException(status_code=409, detail="Start WhatsApp pairing before requesting a QR code")
    health_status, health = await _worker_request(supervisor, "GET", "/health")
    if health_status != 200:
        raise HTTPException(status_code=503, detail="WhatsApp worker is not ready")
    if health.get("connected"):
        raise HTTPException(status_code=409, detail="WhatsApp is already connected; no pairing QR is available")
    if not health.get("qr_ready"):
        raise HTTPException(status_code=404, detail="QR code is not ready yet; retry shortly")
    status, payload = await _worker_request(supervisor, "GET", "/qr")
    if status != 200 or not payload.get("qr"):
        raise HTTPException(status_code=404, detail="QR code is not ready yet; retry shortly")
    encoded = str(payload["qr"])
    try:
        base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Worker returned an invalid QR image") from exc
    return {
        "qr_data_url": f"data:image/png;base64,{encoded}",
        "format": "png",
        "refreshed_at": int(time.time()),
    }


@router.post("/qr/refresh")
async def refresh_account_qr(request: Request) -> dict[str, Any]:
    service = _service(request)
    owner_id = _owner(request)
    supervisor = service.worker_manager.get_or_create(owner_id)
    if not supervisor.worker.is_running:
        raise HTTPException(status_code=409, detail="Start WhatsApp pairing before refreshing its QR code")
    health_status, health = await _worker_request(supervisor, "GET", "/health")
    if health_status != 200:
        raise HTTPException(status_code=503, detail="WhatsApp worker is not ready")
    if health.get("connected"):
        raise HTTPException(status_code=409, detail="WhatsApp is already connected; disconnect before pairing again")
    clear_status, _ = await _worker_request(supervisor, "POST", "/onboarding/clear_qr")
    if clear_status != 200:
        raise HTTPException(status_code=502, detail="Could not invalidate the previous QR code")
    pair_status, result = await _worker_request(supervisor, "POST", "/pair")
    if pair_status != 200 or result.get("status") != "pairing_queued":
        raise HTTPException(status_code=502, detail="WhatsApp worker could not refresh the QR code")
    return {"refreshing": True, "message": "Old QR invalidated; a new QR is being generated"}
