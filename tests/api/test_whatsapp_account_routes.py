"""Regression tests for per-account WhatsApp QR/status transitions."""
from __future__ import annotations

import asyncio
import base64
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from elara.api import whatsapp_account_routes as routes


class _Supervisor:
    def __init__(self, running: bool = True):
        self.worker = SimpleNamespace(is_running=running)


class _Service:
    def __init__(self, supervisor):
        self.worker_manager = SimpleNamespace(get_or_create=lambda owner: supervisor)
        self.snapshot = {"running": True, "worker": {"running": True}}

    def status_for_user(self, owner):
        return self.snapshot


def _request():
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))


def _patch_identity(monkeypatch, service):
    monkeypatch.setattr(routes, "_service", lambda request: service)
    monkeypatch.setattr(routes, "_owner", lambda request: "user-123")


def test_qr_endpoint_refuses_qr_after_worker_reports_connected(monkeypatch):
    supervisor = _Supervisor()
    service = _Service(supervisor)
    _patch_identity(monkeypatch, service)
    calls = []

    async def worker_request(_supervisor, method, path):
        calls.append((method, path))
        return 200, {"connected": True, "qr_ready": False}

    monkeypatch.setattr(routes, "_worker_request", worker_request)
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.account_qr(_request()))

    assert error.value.status_code == 409
    assert calls == [("GET", "/health")]


def test_qr_endpoint_waits_until_worker_reports_qr_ready(monkeypatch):
    supervisor = _Supervisor()
    _patch_identity(monkeypatch, _Service(supervisor))
    calls = []

    async def worker_request(_supervisor, method, path):
        calls.append(path)
        return 200, {"connected": False, "qr_ready": False}

    monkeypatch.setattr(routes, "_worker_request", worker_request)
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.account_qr(_request()))

    assert error.value.status_code == 404
    assert calls == ["/health"]


def test_qr_endpoint_returns_image_only_after_health_confirms_ready(monkeypatch):
    supervisor = _Supervisor()
    _patch_identity(monkeypatch, _Service(supervisor))
    encoded = base64.b64encode(b"fake-png").decode("ascii")
    calls = []

    async def worker_request(_supervisor, method, path):
        calls.append(path)
        if path == "/health":
            return 200, {"connected": False, "qr_ready": True}
        return 200, {"qr": encoded}

    monkeypatch.setattr(routes, "_worker_request", worker_request)
    result = asyncio.run(routes.account_qr(_request()))

    assert result["qr_data_url"] == f"data:image/png;base64,{encoded}"
    assert calls == ["/health", "/qr"]


@pytest.mark.parametrize(
    ("health", "expected"),
    [
        ({"connected": False, "qr_ready": False, "connection_state": "reconnecting"}, "reconnecting"),
        ({"connected": False, "qr_ready": True, "connection_state": "waiting_for_qr"}, "waiting_for_qr"),
        ({"connected": True, "qr_ready": False, "connection_state": "connected"}, "connected"),
    ],
)
def test_status_endpoint_preserves_worker_connection_transitions(monkeypatch, health, expected):
    supervisor = _Supervisor()
    service = _Service(supervisor)
    _patch_identity(monkeypatch, service)

    async def worker_request(_supervisor, method, path):
        assert path == "/health"
        return 200, health

    monkeypatch.setattr(routes, "_worker_request", worker_request)
    result = asyncio.run(routes.account_status(_request()))

    assert result["connection_state"] == expected
    assert result["connected"] is bool(health["connected"])
    assert result["qr_ready"] is bool(health["qr_ready"])


def test_status_reports_worker_unreachable_after_restart_race(monkeypatch):
    supervisor = _Supervisor()
    _patch_identity(monkeypatch, _Service(supervisor))

    async def worker_request(_supervisor, method, path):
        return 503, {}

    monkeypatch.setattr(routes, "_worker_request", worker_request)
    result = asyncio.run(routes.account_status(_request()))

    assert result["connection_state"] == "worker_unreachable"
    assert result["worker_reachable"] is False
def test_qr_refresh_refuses_connected_worker_without_clearing_qr(monkeypatch):
    supervisor = _Supervisor()
    _patch_identity(monkeypatch, _Service(supervisor))
    calls = []

    async def worker_request(_supervisor, method, path):
        calls.append((method, path))
        return 200, {"connected": True, "qr_ready": False}

    monkeypatch.setattr(routes, "_worker_request", worker_request)
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.refresh_account_qr(_request()))

    assert error.value.status_code == 409
    assert calls == [("GET", "/health")]


def test_qr_refresh_invalidates_old_qr_before_requesting_new_pair(monkeypatch):
    supervisor = _Supervisor()
    _patch_identity(monkeypatch, _Service(supervisor))
    calls = []

    async def worker_request(_supervisor, method, path):
        calls.append((method, path))
        if path == "/health":
            return 200, {"connected": False, "qr_ready": True}
        if path == "/onboarding/clear_qr":
            return 200, {"state": "ok"}
        return 200, {"status": "pairing_queued"}

    monkeypatch.setattr(routes, "_worker_request", worker_request)
    result = asyncio.run(routes.refresh_account_qr(_request()))

    assert result["refreshing"] is True
    assert calls == [
        ("GET", "/health"),
        ("POST", "/onboarding/clear_qr"),
        ("POST", "/pair"),
    ]


def test_qr_refresh_does_not_start_pairing_if_old_qr_cannot_be_cleared(monkeypatch):
    supervisor = _Supervisor()
    _patch_identity(monkeypatch, _Service(supervisor))
    calls = []

    async def worker_request(_supervisor, method, path):
        calls.append((method, path))
        if path == "/health":
            return 200, {"connected": False, "qr_ready": True}
        return 500, {"error": "clear failed"}

    monkeypatch.setattr(routes, "_worker_request", worker_request)
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.refresh_account_qr(_request()))

    assert error.value.status_code == 502
    assert calls == [("GET", "/health"), ("POST", "/onboarding/clear_qr")]



def test_whatsapp_owner_rejects_unlinked_guest_identity(monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_current_user",
        lambda request: {"sub": "guest-123", "role": "reader", "identity_type": "guest"},
    )
    from elara.api import auth_routes
    monkeypatch.setattr(auth_routes, "is_google_verified_user", lambda identity: False)

    with pytest.raises(HTTPException) as error:
        routes._owner(_request())

    assert error.value.status_code == 403
    assert "verified Google account" in str(error.value.detail)


def test_whatsapp_owner_uses_verified_google_identity(monkeypatch):
    monkeypatch.setattr(
        routes,
        "get_current_user",
        lambda request: {"sub": "member@example.com", "role": "reader", "identity_type": "google"},
    )
    from elara.api import auth_routes
    monkeypatch.setattr(auth_routes, "is_google_verified_user", lambda identity: identity == "member@example.com")

    assert routes._owner(_request()) == "member@example.com"
