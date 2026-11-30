"""
Request audit middleware for ELARA FastAPI application.

Records every HTTP request to the tamper-resistant audit log with:
    method, params, session_id, user_id, result, duration, ip, role

Rewrites extend the existing `audit_middleware` in `api/server.py` by adding
the missing `ip` field and full request/response capture. The underlying
writer used is `AuditLogWriter` (log/audit_writer.py), which provides:

    - JSONL records with HMAC-SHA256 chain per record
    - append-only, 10 MB rotation x 10 files
    - chain.meta.json with verify()
    - secret redaction (secrets/passwords)

The middleware is registered AFTER `api_key_middleware` so it runs inside
(after) the auth decision; identity is resolved via `get_current_identity`.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Awaitable, Callable

from fastapi import Request
from fastapi.responses import JSONResponse

from elara.log import get_audit_writer

from elara.log.audit_redact import redact_structured as _redact_structured
from elara.log.audit_redact import _redact_string as _regex_redact

_MAX_BODY_BYTES = 100 * 1024


async def _read_body_limited(request: Request) -> bytes:
    """Read the request body, truncating large bodies to avoid memory bloat."""
    body = await request.body()
    if len(body) > _MAX_BODY_BYTES:
        return body[:_MAX_BODY_BYTES] + b"...(truncated)"
    return body


def _redact_text(text: str, max_len: int = 100 * 1024) -> str:
    """Redact secrets from a raw text string.

    JSON text is structurally redacted (so nested secrets and sensitive keys
    are caught); anything else falls back to regex scrubbing, which is the
    only coverage for plain-text response bodies (e.g. tool output).
    """
    if not isinstance(text, str):
        return text
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return _regex_redact(text, max_len)
    redacted = _redact_structured(parsed)
    return json.dumps(redacted, separators=(",", ":"), ensure_ascii=True, sort_keys=True)


def _redact_params(
    params: dict[str, Any] | list[Any] | None | str, max_len: int = 256
) -> Any:
    """Redact sensitive fields from request params/body before logging."""
    if params is None:
        return None
    if isinstance(params, str):
        # Fallback: treat raw string as JSON text to parse, or return as-is
        try:
            import json as _json

            parsed = _json.loads(params)
            return _redact_structured(parsed)
        except (json.JSONDecodeError, TypeError):
            return _regex_redact(params, max_len)
    try:
        from elara.log.audit_redact import redact_structured

        return redact_structured(params)
    except Exception:
        return params


def _extract_identity(request: Request) -> dict[str, Any]:
    """Extract actor identity (type, id, session, role) from the request."""
    from elara.api.auth_routes import get_current_identity

    identity = get_current_identity(request)
    if identity is None:
        return {"type": "public", "id": "", "session": "", "role": ""}
    return {
        "type": identity.get("type", "user"),
        "id": identity.get("id", ""),
        "session": identity.get("session", ""),
        "role": identity.get("role", ""),
    }


async def request_audit_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[JSONResponse]],
) -> JSONResponse:
    """
    FastAPI middleware that records every request to the audit log.

    Records: method, params, session_id, user_id, result, duration, ip, role.
    Idempotent: if the audit writer fails, the middleware degrades silently.
    """
    # Identity resolved AFTER the auth middleware (so it reflects the
    # real authenticated principal, not just a header).
    identity = _extract_identity(request)

    t0 = time.monotonic()
    status_code = 500
    response: JSONResponse | None = None
    body = None

    try:
        # Capture request body so it can be logged (truncated for large bodies).
        request._body = await _read_body_limited(request)
        body = _redact_params(request._body.decode("utf-8", errors="replace"))

        response = await call_next(request)
        status_code = response.status_code
    except Exception as exc:
        status_code = getattr(exc, "status_code", 500)
        # Re-raise so the exception is not swallowed.
        raise
    finally:
        duration_ms = round((time.monotonic() - t0) * 1000, 2)

        # Build outcome dict.
        outcome: dict[str, Any] = {
            "status_code": status_code,
            "duration_ms": duration_ms,
        }
        # Authenticated flag from identity.
        outcome["authenticated"] = identity.get("type") != "public"

        # Capture response body for result recording.
        try:
            if response is not None:
                response_body = b""
                async for chunk in response.body_iterator:
                    response_body += chunk
                response_body = response_body[:_MAX_BODY_BYTES]
                outcome["result"] = _redact_text(
                    response_body.decode("utf-8", errors="replace"),
                    max_len=_MAX_BODY_BYTES,
                )
        except Exception:
            outcome["result"] = None

        # Resolve client IP.
        client = request.client
        ip = client.host if client is not None else ""

        # Write audit record via AuditLogWriter.
        try:
            writer = get_audit_writer()
            writer.record(
                event_type="api_request",
                actor=identity,
                action=f"{request.method} {request.url.path}",
                target=f"{request.method} {request.url.path} {request.url.query}",
                outcome=outcome,
                details={
                    "params": body,
                    "ip": ip,
                    "user_agent": request.headers.get("user-agent", ""),
                },
            )
        except Exception:
            # Audit must never break the API.
            pass

    return response
