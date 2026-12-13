"""Regression tests for authenticated WhatsApp account ownership."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from elara.api import whatsapp_account_routes as routes
from elara.api import auth_routes


def _request_with_untrusted_owner_fields():
    # These values must never override the verified session subject.
    return SimpleNamespace(
        headers={},
        state=SimpleNamespace(
            owner_id="attacker-account",
            user_id="attacker-account",
            account_id="attacker-account",
            tenant_id="attacker-account",
        ),
    )


def test_whatsapp_owner_comes_only_from_verified_session_subject(monkeypatch):
    monkeypatch.setattr(routes, "get_current_user", lambda request: {"sub": "verified-account"})
    monkeypatch.setattr(auth_routes, "is_google_verified_user", lambda owner: owner == "verified-account")

    assert routes._owner(_request_with_untrusted_owner_fields()) == "verified-account"


def test_whatsapp_owner_rejects_missing_session_subject(monkeypatch):
    monkeypatch.setattr(routes, "get_current_user", lambda request: {"email": "person@example.com"})
    monkeypatch.setattr(auth_routes, "is_google_verified_user", lambda owner: True)

    with pytest.raises(HTTPException) as error:
        routes._owner(_request_with_untrusted_owner_fields())

    assert error.value.status_code == 401


def test_whatsapp_owner_rejects_unverified_google_account(monkeypatch):
    monkeypatch.setattr(routes, "get_current_user", lambda request: {"sub": "unverified-account"})
    monkeypatch.setattr(auth_routes, "is_google_verified_user", lambda owner: False)

    with pytest.raises(HTTPException) as error:
        routes._owner(_request_with_untrusted_owner_fields())

    assert error.value.status_code == 403
