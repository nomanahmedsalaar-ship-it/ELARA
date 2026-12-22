"""Regression tests for central API authentication enforcement."""

from __future__ import annotations

import os

os.environ.setdefault("ELARA_JWT_SECRET", "unit-test-jwt-secret-never-use-in-production")

import pytest
from starlette.requests import Request
from starlette.responses import Response
from fastapi import HTTPException

from elara.api import server
from elara.api import auth_routes
from elara.api import onboarding_consolidated


def make_request(
    path: str,
    headers: dict[str, str] | None = None,
    host: str = "203.0.113.10",
) -> Request:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("utf-8"),
            "query_string": b"",
            "headers": raw_headers,
            "client": (host, 12345),
            "server": ("testserver", 80),
        }
    )


def make_websocket(
    path: str,
    query: str = "",
    headers: dict[str, str] | None = None,
) -> server.WebSocket:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    async def receive():
        return {"type": "websocket.connect"}

    async def send(_message):
        return None

    return server.WebSocket(
        {
            "type": "websocket",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "scheme": "ws",
            "path": path,
            "raw_path": path.encode("utf-8"),
            "query_string": query.encode("ascii"),
            "headers": raw_headers,
            "client": ("203.0.113.10", 12345),
            "server": ("testserver", 80),
            "subprotocols": [],
        },
        receive,
        send,
    )


async def allow_request(_request: Request) -> Response:
    return Response("allowed", status_code=204)


async def invoke(
    path: str,
    headers: dict[str, str] | None = None,
    host: str = "203.0.113.10",
) -> Response:
    return await server.api_key_middleware(make_request(path, headers, host), allow_request)


@pytest.fixture(autouse=True)
def strict_auth_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ELARA_JWT_SECRET", "unit-test-jwt-secret-never-use-in-production")
    monkeypatch.setattr(server, "_API_KEY", "")
    monkeypatch.setattr(server, "_DEV_MODE", False)


@pytest.mark.asyncio
async def test_protected_route_rejects_missing_and_invalid_bearer() -> None:
    missing = await invoke("/v1/system/metrics")
    invalid = await invoke(
        "/v1/system/metrics",
        {"Authorization": "Bearer not-a-real-jwt"},
    )
    assert missing.status_code == 401
    assert invalid.status_code == 401


@pytest.mark.asyncio
async def test_protected_route_accepts_only_valid_signed_jwt(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    auth_routes._get_or_create_google_user("admin@example.test", "Admin")
    auth_routes._get_or_create_google_user("reader@example.test", "Reader")
    connection = auth_routes._connect_users_db()
    try:
        connection.execute(
            "UPDATE users SET role='reader', account_status='approved' WHERE email='reader@example.test'"
        )
        connection.commit()
    finally:
        connection.close()
    token = auth_routes._create_access_token("reader@example.test", "reader")
    accepted = await invoke(
        "/v1/system/metrics",
        {"Authorization": f"Bearer {token}"},
    )
    assert accepted.status_code == 204

    monkeypatch_secret = "different-secret"
    from jose import jwt

    forged = jwt.encode(
        {"sub": "reader@example.test", "role": "reader"},
        monkeypatch_secret,
        algorithm="HS256",
    )
    rejected = await invoke(
        "/v1/system/metrics",
        {"Authorization": f"Bearer {forged}"},
    )
    assert rejected.status_code == 401


@pytest.mark.asyncio
async def test_api_key_is_never_accepted_unless_configured_and_exact() -> None:
    unconfigured = await invoke(
        "/v1/system/metrics",
        {"X-API-Key": "any-non-empty-value"},
    )
    assert unconfigured.status_code == 401

    server._API_KEY = "configured-test-api-key"
    wrong = await invoke(
        "/v1/system/metrics",
        {"X-API-Key": "wrong-key"},
    )
    correct = await invoke(
        "/v1/system/metrics",
        {"X-API-Key": "configured-test-api-key"},
    )
    assert wrong.status_code == 401
    assert correct.status_code == 204


@pytest.mark.asyncio
async def test_invalid_bearer_does_not_downgrade_to_valid_api_key() -> None:
    server._API_KEY = "configured-test-api-key"
    response = await invoke(
        "/v1/system/metrics",
        {
            "Authorization": "Bearer invalid",
            "X-API-Key": "configured-test-api-key",
        },
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_dev_bypass_is_localhost_only_and_requires_explicit_flag() -> None:
    server._DEV_MODE = True
    local = await invoke("/v1/system/metrics", host="127.0.0.1")
    remote = await invoke("/v1/system/metrics", host="203.0.113.10")
    assert local.status_code == 204
    assert remote.status_code == 401


@pytest.mark.asyncio
async def test_public_auth_allowlist_is_exact_not_a_broad_prefix() -> None:
    for path in (
        "/health",
        "/onboarding/",
        "/v1/auth/login",
        "/v1/auth/register",
        "/v1/auth/household-status",
        "/v1/auth/change-password",
        "/api/help/docs",
    ):
        response = await invoke(path)
        assert response.status_code == 204, path

    for path in (
        "/v1/auth/me",
        "/v1/auth/logout",
        "/v1/service/internal",
    ):
        response = await invoke(path)
        assert response.status_code == 401, path


@pytest.mark.asyncio
async def test_websocket_identity_requires_valid_signed_token(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    auth_routes._get_or_create_google_user("admin@example.test", "Admin")
    assert server._websocket_identity(make_websocket("/ws/live")) is None
    assert server._websocket_identity(
        make_websocket("/ws/live", query="token=not-a-jwt")
    ) is None

    token = auth_routes._create_access_token("admin@example.test", "admin")
    # URL credentials are intentionally rejected; the browser uses its
    # HttpOnly cookie during the WebSocket handshake.
    assert server._websocket_identity(
        make_websocket("/ws/live", query=f"token={token}")
    ) is None
    identity = server._websocket_identity(
        make_websocket("/ws/live", headers={
            "cookie": f"elara_access_token={token}",
            "origin": "http://testserver",
            "host": "testserver",
        })
    )
    assert identity is not None
    assert identity["sub"] == "admin@example.test"
    assert identity["role"] == "admin"


@pytest.mark.asyncio
async def test_routes_outside_v1_prefix_are_protected_by_default() -> None:
    for path in (
        "/chat",
        "/tasks",
        "/tasks/task-123",
        "/schedules",
        "/status",
        "/onboarding/status",
        "/ws/live",
    ):
        response = await invoke(path)
        assert response.status_code == 401, path


@pytest.mark.asyncio
async def test_onboarding_wizard_gate_is_loopback_only(monkeypatch: pytest.MonkeyPatch) -> None:
    async def handler(_request: Request) -> dict[str, bool]:
        return {"ok": True}

    gated = onboarding_consolidated._gate(handler)

    local_v4 = await gated(make_request("/onboarding/", host="127.0.0.1"))
    local_v6 = await gated(make_request("/onboarding/", host="::1"))
    local_name = await gated(make_request("/onboarding/", host="localhost"))
    assert local_v4 == {"ok": True}
    assert local_v6 == {"ok": True}
    assert local_name == {"ok": True}

    for remote_host in ("203.0.113.10", "2001:db8::10"):
        with pytest.raises(HTTPException) as denied:
            await gated(make_request("/onboarding/", host=remote_host))
        assert denied.value.status_code == 403


@pytest.mark.asyncio
async def test_disabled_onboarding_returns_404_before_client_check(monkeypatch: pytest.MonkeyPatch) -> None:
    async def handler(_request: Request) -> dict[str, bool]:
        return {"ok": True}

    monkeypatch.setenv("ELARA_ONBOARDING_ENABLED", "false")
    gated = onboarding_consolidated._gate(handler)
    with pytest.raises(HTTPException) as denied:
        await gated(make_request("/onboarding/", host="203.0.113.10"))
    assert denied.value.status_code == 404


@pytest.mark.asyncio
async def test_live_voice_uses_central_provider_settings_for_authenticated_user(monkeypatch):
    from types import SimpleNamespace

    seen = {}

    class ProviderStore:
        def build_user_settings(self, user_id, base_settings):
            seen["user_id"] = user_id
            seen["base_settings"] = base_settings
            return SimpleNamespace(gemini_api_key="", gemini_live_model="gemini-live")

    class FakeWebSocket:
        async def accept(self):
            seen["accepted"] = True

        async def send_json(self, payload):
            seen["payload"] = payload

        async def close(self, code, reason=None):
            seen["closed"] = (code, reason)

    monkeypatch.setattr(
        server,
        "_websocket_identity",
        lambda _websocket: {"sub": "member@example.test", "role": "reader"},
    )
    monkeypatch.setattr(server, "_central_provider_store", ProviderStore())

    websocket = FakeWebSocket()
    await server.live(websocket)

    assert seen["accepted"] is True
    assert seen["user_id"] == "member@example.test"
    assert seen["payload"]["code"] == "GEMINI_NOT_CONFIGURED"
    assert seen["closed"][0] == 1011


@pytest.mark.asyncio
async def test_live_voice_rejects_missing_websocket_identity(monkeypatch):
    class FakeWebSocket:
        def __init__(self):
            self.closed = None

        async def close(self, code, reason=None):
            self.closed = (code, reason)

    monkeypatch.setattr(server, "_websocket_identity", lambda _websocket: None)
    websocket = FakeWebSocket()
    await server.live(websocket)
    assert websocket.closed == (4401, "Authentication required")



@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("identity", "expected_code", "expected_reason"),
    [
        (None, 4401, "Authentication required"),
        (
            {"sub": "reader@example.test", "role": "reader"},
            4403,
            "Administrator role required",
        ),
    ],
)
async def test_live_log_stream_rejects_unauthenticated_and_non_admin_users(
    monkeypatch,
    identity,
    expected_code,
    expected_reason,
):
    class FakeWebSocket:
        def __init__(self):
            self.closed = None
            self.accepted = False

        async def accept(self):
            self.accepted = True

        async def close(self, code, reason=None):
            self.closed = (code, reason)

    monkeypatch.setattr(server, "_websocket_identity", lambda _websocket: identity)
    websocket = FakeWebSocket()

    await server.live_v1(websocket)

    assert websocket.closed == (expected_code, expected_reason)
    assert websocket.accepted is False
