"""Redaction coverage tests.

Verifies that secrets in tool outputs and other non-JSON response bodies are
redacted before being written to the audit log (P0 finding FIND-001..003
coverage + residual risk Risk #4).
"""

from __future__ import annotations

import pytest

from elara.log.request_audit_middleware import _redact_text
from elara.log.audit_redact import assert_no_secrets


@pytest.fixture(autouse=True)
def audit_dev_mode(monkeypatch):
    """Enable the explicitly test-only DevNull key provider for this file."""
    monkeypatch.setenv("ELARA_AUDIT_DEV_MODE", "1")


@pytest.fixture
def audit_dir(tmp_path):
    """Provide a temporary directory for audit logs."""
    return tmp_path / "audit"


class TestRedactText:
    def test_redacts_secrets_in_plain_text_response(self):
        secret_password = "hunter2_secret_1234567890"
        secret_api_key = "sk-devel-prod-abcdef1234567890abcdef1234567890"
        secret_jwt = "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzdGFjIn0."
        body = (
            'Tool=search\n'
            f"password={secret_password}\n"
            f"authorization={secret_jwt}\n"
            f"api_key={secret_api_key}\n"
        )
        redacted = _redact_text(body)
        assert secret_password not in redacted
        assert secret_api_key not in redacted
        assert secret_jwt not in redacted
        assert "[REDACTED]" in redacted

    def test_redacts_nested_json_response(self):
        body = (
            '{"output": "ok", "result": {"password": "pw123", '
            '"url": "postgresql://u:pw123@db"}}'
        )
        redacted = _redact_text(body)
        assert_no_secrets(redacted)
        assert "[REDACTED]" in redacted

    def test_redacts_url_credentials(self):
        body = 'postgres://dbuser:Pa$$w0rd!x9@db.internal:5432/app'
        redacted = _redact_text(body)
        assert_no_secrets(redacted)
        assert "***" in redacted

    def test_json_keeps_safe_text(self):
        body = '{"content": "hello", "count": 42}'
        assert _redact_text(body) == '{"content":"hello","count":42}'


class TestRedactionCoverage:
    """End-to-end: secrets in tool outputs must not reach the audit log."""

    @pytest.mark.asyncio
    async def test_middleware_redacts_tool_output(self, audit_dir, mocker):
        from elara.log.audit_writer import AuditLogWriter

        mock_response = mocker.MagicMock()
        mock_response.status_code = 200
        mock_response.body_iterator = self._async_bytes(
            [
                b"Tool=search\n"
                b"password=hunter2_secret_1234567890\n"
                b"token=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzdGFjIn0.abcd1234\n"
                b"api_key=sk-devel-prod-abcdef1234567890abcdef1234567890\n"
            ]
        )

        mock_get_writer = mocker.patch(
            "elara.log.request_audit_middleware.get_audit_writer"
        )
        mock_record = mocker.patch.object(AuditLogWriter, "record")
        mock_get_writer.return_value = AuditLogWriter(
            directory=str(audit_dir), max_files=10, dev_mode=True
        )

        from fastapi import Request

        req = Request(
            scope={
                "type": "http",
                "method": "POST",
                "path": "/v1/tools/search",
                "query_string": b"",
                "headers": [],
            },
            receive=mocker.AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False}),
        )

        async def fake_next(r):
            return mock_response

        from elara.log.request_audit_middleware import request_audit_middleware

        await request_audit_middleware(req, fake_next)

        outcome = mock_record.call_args[1]["outcome"]
        assert_no_secrets(outcome["result"])
        assert "[REDACTED]" in outcome["result"]

    @staticmethod
    def _async_bytes(chunks):
        """Return an async iterator over the given byte chunks."""
        async def _iter():
            for chunk in chunks:
                yield chunk

        return _iter()

    @pytest.mark.asyncio
    async def test_middleware_redacts_json_tool_output(self, audit_dir, mocker):
        from elara.log.audit_writer import AuditLogWriter

        mock_response = mocker.MagicMock()
        mock_response.status_code = 200
        mock_response.body_iterator = self._async_bytes(
            [
                b'{"output": "ok", "credentials": {"password": "pw123", '
                b'"url": "postgresql://u:pw123@db"}}'
            ]
        )

        mock_get_writer = mocker.patch(
            "elara.log.request_audit_middleware.get_audit_writer"
        )
        mock_record = mocker.patch.object(AuditLogWriter, "record")
        mock_get_writer.return_value = AuditLogWriter(
            directory=str(audit_dir), max_files=10, dev_mode=True
        )

        from fastapi import Request

        req = Request(
            scope={
                "type": "http",
                "method": "POST",
                "path": "/v1/tools/search",
                "query_string": b"",
                "headers": [],
            },
            receive=mocker.AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False}),
        )

        async def fake_next(r):
            return mock_response

        from elara.log.request_audit_middleware import request_audit_middleware

        await request_audit_middleware(req, fake_next)

        outcome = mock_record.call_args[1]["outcome"]
        assert_no_secrets(outcome["result"])
        assert "[REDACTED]" in outcome["result"]
