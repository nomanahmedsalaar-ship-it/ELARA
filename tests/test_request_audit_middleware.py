"""
Tests for the request audit middleware.

Verifies that the middleware records method, params, session_id, user_id,
result, duration, ip, and role for every HTTP request, and that secrets
are redacted before writing to the audit log.
"""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Request
from starlette.responses import JSONResponse

os.environ["ELARA_AUDIT_DEV_MODE"] = "1"

from elara.log.audit_writer import AuditLogWriter
from elara.log.key_provider import DevNullKeyProvider
from elara.log.request_audit_middleware import (
    request_audit_middleware,
    _extract_identity,
    _redact_params,
)

pytest_plugins = ("pytest_asyncio",)


# =============================================================================
# Fixtures
# =============================================================================


def _async_bytes(chunks):
    async def _iter():
        for chunk in chunks:
            yield chunk
    return _iter()


@pytest.fixture
def audit_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def writer(audit_dir):
    w = AuditLogWriter(
        directory=str(audit_dir),
        key_provider=DevNullKeyProvider(),
        dev_mode=True,
    )
    yield w
    w.close()


# =============================================================================
# Identity extraction tests
# =============================================================================


class TestIdentityExtraction:
    def test_public_identity(self):
        from elara.api.auth_routes import get_current_identity

        with patch("elara.api.auth_routes.get_current_identity") as mock_get:
            mock_get.return_value = None

            req = MagicMock()
            req.headers = {}
            result = _extract_identity(req)
            assert result == {"type": "public", "id": "", "session": "", "role": ""}

    def test_user_identity_resolved(self):
        from elara.api.auth_routes import get_current_identity

        with patch("elara.api.auth_routes.get_current_identity") as mock_get:
            mock_get.return_value = {
                "type": "user",
                "id": "alice@elara.local",
                "session": "s123",
                "role": "editor",
            }

            req = MagicMock()
            req.headers = {}
            result = _extract_identity(req)
            assert result["type"] == "user"
            assert result["id"] == "alice@elara.local"
            assert result["session"] == "s123"
            assert result["role"] == "editor"

    def test_sanitize_keys(self):
        """All returned dicts have exactly the required keys."""
        with patch("elara.api.auth_routes.get_current_identity", return_value={
            "type": "user", "id": "u1", "session": "s1", "role": "admin",
            "extra": "field",
        }):
            from elara.log.request_audit_middleware import _extract_identity

            req = MagicMock()
            req.headers = {}
            result = _extract_identity(req)
            assert set(result.keys()) == {"type", "id", "session", "role"}


# =============================================================================
# Redaction tests
# =============================================================================


class TestRedaction:
    def test_redact_dict(self):
        input_data = {
            "password": "hunter2",
            "api_key": "sk_live_12345",
            "safe": "visible",
        }
        result = _redact_params(input_data)
        assert result["password"] == "[REDACTED]"
        assert result["api_key"] == "[REDACTED]"
        assert result["safe"] == "visible"

    def test_redact_list(self):
        input_data = [
            {"token": "abc123"},
            {"safe": "visible"},
        ]
        result = _redact_params(input_data)
        assert result[0]["token"] == "[REDACTED]"
        assert result[1]["safe"] == "visible"

    def test_redact_none(self):
        assert _redact_params(None) is None

    def test_redact_json_string(self):
        input_data = '{"password": "hunter2", "safe": "visible"}'
        result = _redact_params(input_data)
        assert result == {"password": "[REDACTED]", "safe": "visible"}


# =============================================================================
# Middleware tests
# =============================================================================


class TestRequestAuditMiddleware:
    async def test_middleware_records_request(self, audit_dir, mocker, writer):
        """The middleware writes an api_request record for every request."""
        mock_response = mocker.MagicMock()
        mock_response.status_code = 200
        mock_response.body_iterator = _async_bytes([b'{"ok": true}'])

        mock_get_writer = mocker.patch(
            "elara.log.request_audit_middleware.get_audit_writer"
        )
        mock_record = mocker.patch.object(AuditLogWriter, "record")
        mock_get_writer.return_value = writer

        req = Request(
            scope={
                "type": "http",
                "method": "POST",
                "path": "/v1/chat",
                "query_string": b"msg=hello",
                "headers": [],
            },
            receive=mocker.AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False}),
        )
        req._body = b'{"msg": "hello"}'

        async def fake_next(r):
            resp = mocker.AsyncMock()
            resp.status_code = 200
            resp.body_iterator = _async_bytes([b'{"ok": true}'])
            return resp

        response = await request_audit_middleware(req, fake_next)

        assert response.status_code == 200
        mock_record.assert_called_once()
        call_args = mock_record.call_args
        assert call_args[1]["event_type"] == "api_request"
        assert call_args[1]["action"] == "POST /v1/chat"
        assert "msg=hello" in call_args[1]["target"]
        assert call_args[1]["outcome"]["authenticated"] is False

    async def test_middleware_records_ip(self, audit_dir, mocker, writer):
        """The middleware records the client IP in details."""
        mock_response = mocker.MagicMock()
        mock_response.status_code = 200
        mock_response.body_iterator = _async_bytes([b""])

        mock_get_writer = mocker.patch(
            "elara.log.request_audit_middleware.get_audit_writer"
        )
        mock_record = mocker.patch.object(AuditLogWriter, "record")
        mock_get_writer.return_value = writer

        req = Request(
            scope={
                "type": "http",
                "method": "GET",
                "path": "/health",
                "client": ("127.0.0.1", 54321),
                "headers": [],
            },
            receive=mocker.AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False}),
        )

        async def fake_next(r):
            resp = mocker.AsyncMock()
            resp.status_code = 200
            resp.body_iterator = _async_bytes([b""])
            return resp

        response = await request_audit_middleware(req, fake_next)

        mock_record.assert_called_once()
        call_args = mock_record.call_args
        details = call_args[1]["details"]
        assert details["ip"] == "127.0.0.1"

    async def test_middleware_records_result_body(self, audit_dir, mocker, writer):
        """The middleware records the response body as 'result'."""
        mock_response = mocker.MagicMock()
        mock_response.status_code = 200
        mock_response.body_iterator = _async_bytes([b'{"content": "hello"}'])

        mock_get_writer = mocker.patch(
            "elara.log.request_audit_middleware.get_audit_writer"
        )
        mock_record = mocker.patch.object(AuditLogWriter, "record")
        mock_get_writer.return_value = writer

        req = Request(
            scope={"type": "http", "method": "GET", "path": "/health", "headers": []},
            receive=mocker.AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False}),
        )

        async def fake_next(r):
            resp = mocker.AsyncMock()
            resp.status_code = 200
            resp.body_iterator = _async_bytes([b'{"content": "hello"}'])
            return resp

        response = await request_audit_middleware(req, fake_next)

        mock_record.assert_called_once()
        call_args = mock_record.call_args
        outcome = call_args[1]["outcome"]
        assert json.loads(outcome["result"]) == {"content": "hello"}

    async def test_middleware_redacts_secrets(self, audit_dir, mocker, writer):
        """Secret values in request body must not appear in the audit log."""
        mock_response = mocker.MagicMock()
        mock_response.status_code = 200
        mock_response.body_iterator = _async_bytes([b""])

        mock_get_writer = mocker.patch(
            "elara.log.request_audit_middleware.get_audit_writer"
        )
        mock_record = mocker.patch.object(AuditLogWriter, "record")
        mock_get_writer.return_value = writer

        req = Request(
            scope={"type": "http", "method": "POST", "path": "/api/auth/login", "headers": []},
            receive=mocker.AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False}),
        )
        req._body = b'{"username": "user", "password": "hunter2", "api_key": "sk_12345"}'

        async def fake_next(r):
            resp = mocker.AsyncMock()
            resp.status_code = 200
            resp.body_iterator = _async_bytes([b"{}"])
            return resp

        response = await request_audit_middleware(req, fake_next)

        mock_record.assert_called_once()
        call_args = mock_record.call_args
        details = call_args[1]["details"]
        params = details["params"]
        assert "hunter2" not in str(params)
        assert "sk_12345" not in str(params)

    async def test_middleware_does_not_break_api(self, audit_dir, mocker, writer):
        """If the audit writer fails, the API still responds normally."""
        mocker.patch(
            "elara.log.request_audit_middleware.get_audit_writer",
            side_effect=Exception("audit down"),
        )

        req = Request(
            scope={"type": "http", "method": "GET", "path": "/health", "headers": []},
            receive=mocker.AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False}),
        )

        async def fake_next(r):
            resp = mocker.AsyncMock()
            resp.status_code = 200
            return resp

        response = await request_audit_middleware(req, fake_next)
        assert response.status_code == 200
