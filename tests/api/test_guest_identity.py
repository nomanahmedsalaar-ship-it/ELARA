"""Persistent local guest identity and session isolation tests."""
from __future__ import annotations

import hashlib

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from elara.api import auth_routes, google_auth_routes


def _client() -> TestClient:
    app = FastAPI()
    auth_routes.register_routes(app)
    return TestClient(app)


def test_guest_can_start_without_google_and_identity_survives_request_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-guest-secret-that-is-long-enough")
    client = _client()

    started = client.post("/v1/auth/guest")
    assert started.status_code == 201
    body = started.json()
    assert body["identity_type"] == "guest"
    assert body["role"] == "reader"
    assert client.cookies.get("elara_access_token")
    cookie_header = started.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie_header
    assert "samesite=strict" in cookie_header
    assert "max-age=2592000" in cookie_header  # 30 days; matches guest JWT expiry

    current = client.get("/v1/auth/me")
    assert current.status_code == 200
    assert current.json()["email"] == f"guest-{body['user_id']}@local.elara"

    # A new API app/process using the same persistent data directory accepts
    # the same HttpOnly cookie and resolves the same server-side guest profile.
    second_client = _client()
    second_client.cookies.set("elara_access_token", client.cookies.get("elara_access_token"))
    resumed = second_client.get("/v1/auth/me")
    assert resumed.status_code == 200
    assert resumed.json() == current.json()


def test_guest_sessions_are_separate_and_unknown_guest_tokens_are_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-guest-secret-that-is-long-enough")
    first = _client()
    second = _client()

    first_identity = first.post("/v1/auth/guest").json()
    second_identity = second.post("/v1/auth/guest").json()
    assert first_identity["user_id"] != second_identity["user_id"]

    token = first.cookies.get("elara_access_token")
    connection = auth_routes._connect_users_db()
    try:
        connection.execute(
            "DELETE FROM guest_identities WHERE guest_id=?",
            (first_identity["user_id"],),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(HTTPException) as error:
        auth_routes.validate_active_user_claims(auth_routes._decode_access_token(token))
    assert error.value.status_code == 401


def _issue_google_otp(email: str, code: str = "123456") -> str:
    import hashlib
    import secrets
    import time

    challenge_id = secrets.token_urlsafe(32)
    salt = secrets.token_hex(16)
    code_hash = hashlib.pbkdf2_hmac(
        "sha256", code.encode(), salt.encode(), 200_000
    ).hex()
    connection = google_auth_routes._db()
    try:
        connection.execute(
            """INSERT INTO email_otps
               (challenge_id,email,code_salt,code_hash,expires_at)
               VALUES (?,?,?,?,?)""",
            (
                hashlib.sha256(challenge_id.encode()).hexdigest(),
                email,
                salt,
                code_hash,
                int(time.time()) + 600,
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return challenge_id


def test_google_otp_links_guest_without_changing_data_owner_id(tmp_path, monkeypatch):
    from elara.security.account_backup import AccountBackupManager

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-guest-link-secret-that-is-long-enough")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    google_user = auth_routes._get_or_create_google_user("owner@example.com", "Owner")
    assert google_user["account_status"] == "approved"

    app = FastAPI()
    auth_routes.register_routes(app)
    google_auth_routes.register_google_auth_routes(app)
    client = TestClient(app)

    guest = client.post("/v1/auth/guest")
    assert guest.status_code == 201
    guest_id = guest.json()["user_id"]
    old_guest_token = client.cookies.get("elara_access_token")

    # Put existing account data under the guest's stable identity before linking.
    manager = AccountBackupManager(tmp_path)
    guest_data = manager.account_path(guest_id)
    guest_data.mkdir(parents=True)
    (guest_data / "existing-chat-marker.json").write_text('{"kept":true}', encoding="utf-8")

    challenge = _issue_google_otp("owner@example.com")
    linked = client.post(
        "/v1/auth/google/verify-otp",
        json={"challenge_id": challenge, "code": "123456"},
        headers={"Origin": "http://testserver"},
    )
    assert linked.status_code == 200
    assert linked.json()["email"] == "owner@example.com"

    # Linking rotates the guest token version so a copied old guest cookie
    # cannot continue accessing the now Google-linked private identity.
    with pytest.raises(HTTPException) as revoked_guest:
        auth_routes.validate_active_user_claims(
            auth_routes._decode_access_token(old_guest_token)
        )
    assert revoked_guest.value.status_code == 401

    token = client.cookies.get("elara_access_token")
    claims = auth_routes.validate_active_user_claims(auth_routes._decode_access_token(token))
    assert claims["identity_type"] == "guest_linked"
    assert claims["sub"] == guest_id
    assert claims["email"] == "owner@example.com"
    assert client.get("/v1/auth/me").json()["identity_type"] == "guest_linked"
    assert client.get("/v1/auth/me").json()["email"] == "owner@example.com"
    assert auth_routes.is_google_verified_user(guest_id) is True
    # Admin authorization continues to use the linked Google email, while
    # user data ownership remains the stable guest ID.
    admin_listing = client.get("/v1/admin/users")
    assert admin_listing.status_code == 200
    assert any(user["email"] == "owner@example.com" for user in admin_listing.json()["users"])
    # A later Google sign-in from a different browser must resolve to the
    # same stable guest owner ID even though that browser has no guest cookie.
    second_device = TestClient(app)
    second_challenge = _issue_google_otp("owner@example.com")
    second_login = second_device.post(
        "/v1/auth/google/verify-otp",
        json={"challenge_id": second_challenge, "code": "123456"},
    )
    assert second_login.status_code == 200
    second_claims = auth_routes.validate_active_user_claims(
        auth_routes._decode_access_token(second_device.cookies.get("elara_access_token"))
    )
    assert second_claims["sub"] == guest_id
    assert second_device.get("/v1/auth/me").json()["identity_type"] == "guest_linked"

    assert manager.inventory(guest_id)["files"] == 1
    assert manager.inventory("owner@example.com")["files"] == 0


def test_one_google_account_cannot_be_linked_to_two_guest_identities(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-guest-link-secret-that-is-long-enough")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    auth_routes._get_or_create_google_user("owner@example.com", "Owner")

    app = FastAPI()
    auth_routes.register_routes(app)
    google_auth_routes.register_google_auth_routes(app)
    first = TestClient(app)
    second = TestClient(app)
    assert first.post("/v1/auth/guest").status_code == 201
    assert second.post("/v1/auth/guest").status_code == 201

    first_challenge = _issue_google_otp("owner@example.com")
    assert first.post(
        "/v1/auth/google/verify-otp",
        json={"challenge_id": first_challenge, "code": "123456"},
        headers={"Origin": "http://testserver"},
    ).status_code == 200

    second_challenge = _issue_google_otp("owner@example.com")
    conflict = second.post(
        "/v1/auth/google/verify-otp",
        json={"challenge_id": second_challenge, "code": "123456"},
        headers={"Origin": "http://testserver"},
    )
    assert conflict.status_code == 409


def test_guest_recovery_code_restores_same_identity_once_and_revokes_old_session(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-guest-recovery-secret-that-is-long-enough")
    app = _client().app
    client = TestClient(app)

    started = client.post("/v1/auth/guest")
    assert started.status_code == 201
    guest_id = started.json()["user_id"]
    old_token = client.cookies.get("elara_access_token")

    issued = client.post(
        "/v1/auth/guest/recovery-code",
        headers={"Origin": "http://testserver"},
    )
    assert issued.status_code == 200
    recovery_code = issued.json()["recovery_code"]
    assert len(recovery_code) >= 32

    # The database stores only a one-way digest, never the bearer recovery code.
    connection = auth_routes._connect_users_db()
    try:
        stored = connection.execute(
            "SELECT code_hash FROM guest_recovery_codes WHERE guest_id=?",
            (guest_id,),
        ).fetchone()
        assert stored is not None
        assert stored["code_hash"] != recovery_code
        assert stored["code_hash"] == hashlib.sha256(recovery_code.encode()).hexdigest()
    finally:
        connection.close()

    recovered_client = TestClient(app)
    recovered = recovered_client.post(
        "/v1/auth/guest/recover",
        json={"recovery_code": recovery_code},
    )
    assert recovered.status_code == 200
    assert recovered.json()["user_id"] == guest_id
    assert recovered_client.get("/v1/auth/me").status_code == 200

    # Recovery rotates the session version; the stolen/lost browser cookie is no longer valid.
    with pytest.raises(HTTPException) as revoked:
        auth_routes.validate_active_user_claims(auth_routes._decode_access_token(old_token))
    assert revoked.value.status_code == 401

    replay = TestClient(app).post(
        "/v1/auth/guest/recover",
        json={"recovery_code": recovery_code},
    )
    assert replay.status_code == 401


def test_guest_recovery_code_rotation_invalidates_previous_code(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-guest-recovery-secret-that-is-long-enough")
    client = TestClient(_client().app)
    assert client.post("/v1/auth/guest").status_code == 201

    first = client.post(
        "/v1/auth/guest/recovery-code",
        headers={"Origin": "http://testserver"},
    )
    second = client.post(
        "/v1/auth/guest/recovery-code",
        headers={"Origin": "http://testserver"},
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["recovery_code"] != second.json()["recovery_code"]

    invalidated = TestClient(client.app).post(
        "/v1/auth/guest/recover",
        json={"recovery_code": first.json()["recovery_code"]},
    )
    assert invalidated.status_code == 401


def test_linked_google_guest_cannot_create_guest_recovery_code(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-guest-recovery-secret-that-is-long-enough")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    auth_routes._get_or_create_google_user("linked@example.com", "Linked")
    app = FastAPI()
    auth_routes.register_routes(app)
    google_auth_routes.register_google_auth_routes(app)
    client = TestClient(app)
    assert client.post("/v1/auth/guest").status_code == 201
    challenge = _issue_google_otp("linked@example.com")
    assert client.post(
        "/v1/auth/google/verify-otp",
        json={"challenge_id": challenge, "code": "123456"},
        headers={"Origin": "http://testserver"},
    ).status_code == 200
    denied = client.post(
        "/v1/auth/guest/recovery-code",
        headers={"Origin": "http://testserver"},
    )
    assert denied.status_code == 403


# Existing identity/linking tests exercise guest mechanics independently of the
# household bootstrap gate. Dedicated tests below cover the real gate itself.
_REAL_HOUSEHOLD_GATE = auth_routes.require_household_guest_access_ready


@pytest.fixture(autouse=True)
def _bypass_household_gate_for_identity_unit_tests(monkeypatch):
    monkeypatch.setattr(auth_routes, "require_household_guest_access_ready", lambda: None)


def test_household_guest_gate_rejects_before_first_verified_admin(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-household-gate-secret-long-enough")
    with pytest.raises(HTTPException) as denied:
        _REAL_HOUSEHOLD_GATE()
    assert denied.value.status_code == 403
    assert "first administrator" in denied.value.detail


def test_household_guest_gate_opens_after_first_admin_even_before_provider_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-household-gate-secret-long-enough")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    admin = auth_routes._get_or_create_google_user("admin@example.com", "Admin")
    assert admin["role"] == "admin"

    # The user's requirement is explicit: LAN guest access turns on after
    # the first verified Admin login, not after provider configuration.
    _REAL_HOUSEHOLD_GATE()


def test_household_status_exposes_only_setup_flags(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-household-status-secret-long")
    client = _client()
    response = client.get("/v1/auth/household-status")
    assert response.status_code == 200
    assert response.json() == {
        "admin_configured": False,
        "provider_configured": False,
        "guest_access_enabled": False,
    }

    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    auth_routes._get_or_create_google_user("admin@example.com", "Admin")

    class EmptyProviderStore:
        def list_providers(self):
            return []

    monkeypatch.setattr(
        "elara.providers.CentralProviderConfigStore",
        EmptyProviderStore,
    )
    response = client.get("/v1/auth/household-status")
    assert response.status_code == 200
    assert response.json() == {
        "admin_configured": True,
        "provider_configured": False,
        "guest_access_enabled": True,
    }

    class ConfiguredProviderStore:
        def list_providers(self):
            return ["gemini"]

    monkeypatch.setattr(
        "elara.providers.CentralProviderConfigStore",
        ConfiguredProviderStore,
    )
    response = client.get("/v1/auth/household-status")
    assert response.status_code == 200
    assert response.json()["guest_access_enabled"] is True
    assert response.json()["provider_configured"] is True


def test_guest_creation_endpoint_is_blocked_until_first_admin_login(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-household-endpoint-secret-long")
    monkeypatch.setattr(auth_routes, "require_household_guest_access_ready", _REAL_HOUSEHOLD_GATE)
    client = _client()

    denied = client.post("/v1/auth/guest")
    assert denied.status_code == 403

    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    admin = auth_routes._get_or_create_google_user("admin@example.com", "Admin")
    assert admin["role"] == "admin"

    allowed = client.post("/v1/auth/guest")
    assert allowed.status_code == 201
    assert allowed.json()["identity_type"] == "guest"
