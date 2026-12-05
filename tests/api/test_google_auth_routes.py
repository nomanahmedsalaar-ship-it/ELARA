"""Focused tests for Google OAuth route configuration and state validation."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from elara.api.google_auth_routes import register_google_auth_routes


def _client() -> TestClient:
    app = FastAPI()
    register_google_auth_routes(app)
    return TestClient(app)


def test_google_start_requires_client_configuration(monkeypatch):
    monkeypatch.delenv("ELARA_GOOGLE_CLIENT_ID", raising=False)
    response = _client().get("/v1/auth/google/start")
    assert response.status_code == 503
    assert "ELARA_GOOGLE_CLIENT_ID" in response.json()["detail"]


def test_google_callback_rejects_unknown_state(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "test-client")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("ELARA_GOOGLE_REDIRECT_URI", "http://localhost/callback")
    response = _client().get(
        "/v1/auth/google/callback",
        params={"code": "fake-code", "state": "x" * 32},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid or expired OAuth state"


def test_otp_verification_rejects_unknown_challenge(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    response = _client().post(
        "/v1/auth/google/verify-otp",
        json={"challenge_id": "x" * 32, "code": "123456"},
    )
    assert response.status_code == 401


def test_dashboard_offers_google_signup_and_continue_actions():
    auth_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "auth.js"
    source = auth_script.read_text(encoding="utf-8")
    assert 'id="elara-google-signup"' in source
    assert 'id="elara-google-signin"' in source
    assert 'addEventListener("click", startGoogle)' in source
    assert 'window.location.assign("/v1/auth/google/start")' in source
    assert "signupButton.hidden = true" in source



def test_new_google_accounts_wait_for_admin_approval(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    first = auth._get_or_create_google_user("first@example.com", "First")
    second = auth._get_or_create_google_user("second@example.com", "Second")
    assert first["role"] == "admin"
    assert first["account_status"] == "approved"
    assert second["role"] == "reader"
    assert second["account_status"] == "pending"


def test_admin_can_approve_pending_google_account(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-google-approval")
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    auth._get_or_create_google_user("first@example.com", "First")
    auth._get_or_create_google_user("second@example.com", "Second")
    client = _client()
    admin_token = auth._create_access_token("first@example.com", "admin")
    headers = {"Authorization": f"Bearer {admin_token}"}
    pending = client.get("/v1/admin/users/pending", headers=headers)
    assert pending.status_code == 200
    assert [user["email"] for user in pending.json()["users"]] == ["second@example.com"]
    approved = client.post(
        "/v1/admin/users/approve",
        headers=headers,
        json={"email": "second@example.com"},
    )
    assert approved.status_code == 200
    assert approved.json()["approved"] is True
    assert client.get("/v1/admin/users/pending", headers=headers).json()["users"] == []


def test_non_admin_cannot_approve_google_account(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-google-approval")
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    auth._get_or_create_google_user("admin@example.com", "Admin")
    auth._get_or_create_google_user("reader@example.com", "Reader")
    connection = auth._connect_users_db()
    try:
        connection.execute(
            "UPDATE users SET role='reader', account_status='approved' WHERE email='reader@example.com'"
        )
        connection.commit()
    finally:
        connection.close()
    with auth._users_lock:
        auth._users["reader@example.com"]["role"] = "reader"
        auth._users["reader@example.com"]["account_status"] = "approved"
    client = _client()
    token = auth._create_access_token("reader@example.com", "reader")
    response = client.get(
        "/v1/admin/users/pending",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403



def test_admin_can_disable_and_reenable_account_and_old_access_is_blocked(monkeypatch, tmp_path):
    import pytest
    from fastapi import HTTPException
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-account-management")
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    auth._get_or_create_google_user("admin@example.com", "Admin")
    auth._get_or_create_google_user("member@example.com", "Member")
    client = _client()
    admin_token = auth._create_access_token("admin@example.com", "admin")
    member_token = auth._create_access_token("member@example.com", "reader")
    headers = {"Authorization": f"Bearer {admin_token}"}

    disabled = client.post(
        "/v1/admin/users/disable", headers=headers,
        json={"email": "member@example.com"},
    )
    assert disabled.status_code == 200
    with pytest.raises(HTTPException) as exc:
        auth.validate_active_user_claims(auth._decode_access_token(member_token))
    assert exc.value.status_code == 401

    enabled = client.post(
        "/v1/admin/users/enable", headers=headers,
        json={"email": "member@example.com"},
    )
    assert enabled.status_code == 200
    with pytest.raises(HTTPException) as revoked:
        auth.validate_active_user_claims(auth._decode_access_token(member_token))
    assert revoked.value.status_code == 401
    fresh_token = auth._create_access_token("member@example.com", "reader")
    assert auth.validate_active_user_claims(auth._decode_access_token(fresh_token))["role"] == "reader"


def test_admin_cannot_disable_self_or_last_admin(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-account-management")
    from elara.api import auth_routes as auth

    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    auth._get_or_create_google_user("admin@example.com", "Admin")
    client = _client()
    token = auth._create_access_token("admin@example.com", "admin")
    response = client.post(
        "/v1/admin/users/disable",
        headers={"Authorization": f"Bearer {token}"},
        json={"email": "admin@example.com"},
    )
    assert response.status_code == 409
    assert "own administrator" in response.json()["detail"]


def test_non_admin_cannot_list_or_disable_accounts(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-account-management")
    from elara.api import auth_routes as auth

    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    auth._get_or_create_google_user("admin@example.com", "Admin")
    auth._get_or_create_google_user("member@example.com", "Member")
    auth._get_or_create_google_user("reader@example.com", "Reader")
    connection = auth._connect_users_db()
    try:
        connection.execute(
            "UPDATE users SET role='reader', account_status='approved' WHERE email='reader@example.com'"
        )
        connection.commit()
    finally:
        connection.close()
    with auth._users_lock:
        auth._users["reader@example.com"]["role"] = "reader"
        auth._users["reader@example.com"]["account_status"] = "approved"
    client = _client()
    token = auth._create_access_token("reader@example.com", "reader")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/v1/admin/users", headers=headers).status_code == 403
    assert client.post(
        "/v1/admin/users/disable", headers=headers,
        json={"email": "admin@example.com"},
    ).status_code == 403



def test_admin_can_preview_and_prepare_account_deletion_without_purging(monkeypatch, tmp_path):
    import pytest
    from fastapi import HTTPException
    from elara.api import auth_routes as auth
    from elara.security.account_backup import AccountBackupManager

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-deletion-preparation")
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    auth._get_or_create_google_user("admin@example.com", "Admin")
    auth._get_or_create_google_user("member@example.com", "Member")

    member_data = AccountBackupManager(tmp_path).account_path("member@example.com")
    member_data.mkdir(parents=True)
    private_file = member_data / "memory.json"
    private_file.write_text('{"private":"keep"}', encoding="utf-8")

    client = _client()
    admin_token = auth._create_access_token("admin@example.com", "admin")
    member_token = auth._create_access_token("member@example.com", "reader")
    headers = {"Authorization": f"Bearer {admin_token}"}

    preview = client.get(
        "/v1/admin/users/deletion-preview",
        params={"email": "member@example.com"},
        headers=headers,
    )
    assert preview.status_code == 200
    assert preview.json()["personal_data"]["files"] == 1
    assert preview.json()["purge_performed"] is False

    prepared = client.post(
        "/v1/admin/users/prepare-deletion",
        headers=headers,
        json={"email": "member@example.com"},
    )
    assert prepared.status_code == 200
    assert prepared.json()["prepared"] is True
    assert prepared.json()["account_data_preserved"] is True
    assert prepared.json()["purge_performed"] is False
    assert private_file.read_text(encoding="utf-8") == '{"private":"keep"}'

    with pytest.raises(HTTPException) as revoked:
        auth.validate_active_user_claims(auth._decode_access_token(member_token))
    assert revoked.value.status_code == 403
    connection = auth._connect_users_db()
    try:
        status = connection.execute(
            "SELECT account_status FROM users WHERE email='member@example.com'"
        ).fetchone()["account_status"]
    finally:
        connection.close()
    assert status == "deletion_pending"
