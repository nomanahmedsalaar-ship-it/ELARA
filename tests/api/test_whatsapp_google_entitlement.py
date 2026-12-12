"""Google-account entitlement tests for WhatsApp entry points."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from elara.api import auth_routes
from elara.api import whatsapp_account_routes
from elara.api import onboarding_whatsapp


def test_google_verified_flag_defaults_off_and_is_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(auth_routes, "_users_db_path", lambda: tmp_path / "users.db")
    connection = auth_routes._connect_users_db()
    try:
        connection.execute(
            """INSERT INTO users
               (email,password,role,name,created_at)
               VALUES ('guest@example.test','hash','reader','Guest','now')"""
        )
        connection.commit()
    finally:
        connection.close()

    assert auth_routes.is_google_verified_user("guest@example.test") is False
    user = auth_routes._get_or_create_google_user("guest@example.test", "Guest")
    assert user["google_verified"] == 1
    assert auth_routes.is_google_verified_user("guest@example.test") is True


def test_new_google_member_gets_verified_entitlement_immediately(tmp_path, monkeypatch):
    monkeypatch.setattr(auth_routes, "_users_db_path", lambda: tmp_path / "users.db")
    auth_routes._get_or_create_google_user("first-admin@example.test", "Admin")
    user = auth_routes._get_or_create_google_user("pending@example.test", "Pending")
    assert user["google_verified"] == 1
    assert user["account_status"] == "approved"
    assert auth_routes.is_google_verified_user("pending@example.test") is True


def test_per_account_whatsapp_owner_rejects_non_google_user(monkeypatch):
    monkeypatch.setattr(
        whatsapp_account_routes,
        "get_current_user",
        lambda request: {"sub": "guest@example.test", "role": "reader"},
    )
    monkeypatch.setattr(auth_routes, "is_google_verified_user", lambda email: False)
    with pytest.raises(HTTPException) as error:
        whatsapp_account_routes._owner(SimpleNamespace(method="GET", headers={}, cookies={}))
    assert error.value.status_code == 403
    assert "verified Google account" in error.value.detail


def test_legacy_whatsapp_onboarding_rejects_non_google_admin(monkeypatch):
    monkeypatch.setattr(
        onboarding_whatsapp,
        "get_current_user",
        lambda request: {"sub": "local-admin@example.test", "role": "admin"},
    )
    monkeypatch.setattr(auth_routes, "is_google_verified_user", lambda email: False)
    with pytest.raises(HTTPException) as error:
        onboarding_whatsapp._require_admin(
            SimpleNamespace(method="GET", headers={}, cookies={})
        )
    assert error.value.status_code == 403
    assert "verified Google account" in error.value.detail
