"""Authorization tests for the legacy singleton WhatsApp onboarding routes."""

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from elara.api import onboarding_whatsapp


def _request() -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b"", "server": ("testserver", 80), "client": ("127.0.0.1", 1234), "scheme": "http"})


def test_shared_whatsapp_onboarding_allows_admin(monkeypatch):
    monkeypatch.setattr(onboarding_whatsapp, "get_current_user", lambda request: {"sub": "admin@example.com", "role": "admin"})
    from elara.api import auth_routes
    monkeypatch.setattr(auth_routes, "is_google_verified_user", lambda email: True)
    claims = onboarding_whatsapp._require_admin(_request())
    assert claims["sub"] == "admin@example.com"


@pytest.mark.parametrize("role", ["reader", "editor", None])
def test_shared_whatsapp_onboarding_rejects_non_admin(monkeypatch, role):
    monkeypatch.setattr(onboarding_whatsapp, "get_current_user", lambda request: {"sub": "user@example.com", "role": role})
    with pytest.raises(HTTPException) as exc:
        onboarding_whatsapp._require_admin(_request())
    assert exc.value.status_code == 403


def test_shared_whatsapp_onboarding_rejects_missing_identity(monkeypatch):
    def missing_identity(request):
        raise HTTPException(status_code=401, detail="Missing authorization token")

    monkeypatch.setattr(onboarding_whatsapp, "get_current_user", missing_identity)
    with pytest.raises(HTTPException) as exc:
        onboarding_whatsapp._require_admin(_request())
    assert exc.value.status_code == 401
