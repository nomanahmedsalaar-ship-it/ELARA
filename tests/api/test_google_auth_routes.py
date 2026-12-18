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
    return TestClient(app, follow_redirects=False)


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
    client = _client()
    start = client.get("/v1/auth/google/start")
    assert start.status_code == 302
    response = client.get(
        "/v1/auth/google/callback",
        params={"code": "fake-code", "state": "x" * 32},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "OAuth state does not match this browser session"


def test_google_callback_rejects_state_from_another_browser(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "test-client")
    monkeypatch.setenv("ELARA_GOOGLE_REDIRECT_URI", "https://elara.example.test/v1/auth/google/callback")
    initiating_browser = _client()
    start = initiating_browser.get("/v1/auth/google/start")
    from urllib.parse import parse_qs, urlparse
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]

    other_browser = _client()
    response = other_browser.get(
        "/v1/auth/google/callback",
        params={"code": "fake-code", "state": state},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "OAuth state does not match this browser session"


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
    assert "elara-otp-form" not in source


def test_fresh_browser_requires_google_auth_and_does_not_create_guest_identity():
    auth_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "auth.js"
    source = auth_script.read_text(encoding="utf-8")
    assert "window.prompt" not in source
    assert 'id="elara-google-signup"' in source
    assert 'id="elara-google-signin"' in source
    assert 'window.location.assign("/v1/auth/google/start")' in source
    assert "createGuestIdentity" not in source
    assert "Guest access will only be available after the owner completes ELARA setup." in source



def test_new_google_accounts_are_auto_approved_members_after_first_admin(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    first = auth._get_or_create_google_user("first@example.com", "First")
    second = auth._get_or_create_google_user("second@example.com", "Second")
    assert first["role"] == "admin"
    assert first["account_status"] == "approved"
    assert second["role"] == "reader"
    assert second["account_status"] == "approved"


def test_admin_pending_account_list_is_empty_for_new_google_members(monkeypatch, tmp_path):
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
    assert pending.json()["users"] == []
    legacy_approval = client.post(
        "/v1/admin/users/approve",
        headers=headers,
        json={"email": "second@example.com"},
    )
    assert legacy_approval.status_code == 404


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
    assert revoked.value.status_code == 401
    connection = auth._connect_users_db()
    try:
        status = connection.execute(
            "SELECT account_status FROM users WHERE email='member@example.com'"
        ).fetchone()["account_status"]
    finally:
        connection.close()
    assert status == "deletion_pending"


def test_google_oauth_callback_creates_session_without_email_otp(monkeypatch, tmp_path):
    """Google's verified OAuth identity immediately receives an ELARA session."""
    import requests
    from urllib.parse import parse_qs, urlparse

    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-google-e2e")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "elara-test-client")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_SECRET", "elara-test-secret")
    monkeypatch.setenv("ELARA_GOOGLE_REDIRECT_URI", "https://elara.example.test/v1/auth/google/callback")
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    identity = {"email": "first@example.com", "nonce": ""}

    def fake_identity(*args, **kwargs):
        return FakeResponse({
            "aud": "elara-test-client",
            "iss": "https://accounts.google.com",
            "exp": str(int(__import__("time").time()) + 600),
            "email": identity["email"],
            "email_verified": "true",
            "nonce": identity["nonce"],
        })

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: FakeResponse({"id_token": "verified-google-id-token"}),
    )
    monkeypatch.setattr(requests, "get", fake_identity)

    app = FastAPI()
    class VerifiedProviderStore:
        def list_providers(self):
            return ["gemini"]
        def get_provider(self, provider):
            return {"_elara_connection_verified": True}
    app.state.central_provider_store = VerifiedProviderStore()
    auth.register_routes(app)
    register_google_auth_routes(app)

    class VerifiedProviderStore:
        def list_providers(self):
            return ["gemini"]

        def get_provider(self, name):
            return {"api_key": "test-key", "_elara_connection_verified": True}

    app.state.central_provider_store = VerifiedProviderStore()
    client = TestClient(app, base_url="https://elara.example.test", follow_redirects=False)

    def complete_google_login(email, code):
        identity["email"] = email
        start = client.get("/v1/auth/google/start")
        assert start.status_code == 302
        oauth_query = parse_qs(urlparse(start.headers["location"]).query)
        assert oauth_query["client_id"] == ["elara-test-client"]
        state = oauth_query["state"][0]
        assert oauth_query.get("nonce")
        identity["nonce"] = oauth_query["nonce"][0]
        return client.get(
            "/v1/auth/google/callback",
            params={"code": code, "state": state},
        )

    first_callback = complete_google_login("first@example.com", "first-code")
    assert first_callback.status_code == 303
    assert first_callback.headers["location"] == "/ui/"
    cookie = first_callback.headers["set-cookie"].lower()
    assert "elara_access_token=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie

    first_session = client.get("/v1/auth/me")
    assert first_session.status_code == 200
    assert first_session.json()["email"] == "first@example.com"
    assert first_session.json()["role"] == "admin"

    second_callback = complete_google_login("second@example.com", "second-code")
    assert second_callback.status_code == 303
    second_session = client.get("/v1/auth/me")
    assert second_session.status_code == 200
    assert second_session.json()["email"] == "second@example.com"
    assert second_session.json()["role"] == "reader"


def test_google_callback_rejects_nonce_mismatch_and_consumes_state_once(monkeypatch, tmp_path):
    import requests
    from urllib.parse import parse_qs, urlparse

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "elara-test-client")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_SECRET", "elara-test-secret")
    monkeypatch.setenv("ELARA_GOOGLE_REDIRECT_URI", "https://elara.example.test/v1/auth/google/callback")

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    identity = {"nonce": "deliberately-wrong-nonce"}

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: FakeResponse({"id_token": "verified-google-id-token"}),
    )
    monkeypatch.setattr(
        requests,
        "get",
        lambda *args, **kwargs: FakeResponse({
            "aud": "elara-test-client",
            "iss": "https://accounts.google.com",
            "exp": str(int(__import__("time").time()) + 600),
            "email": "attacker@example.com",
            "email_verified": "true",
            "nonce": identity["nonce"],
        }),
    )

    app = FastAPI()
    register_google_auth_routes(app)
    # The configured HTTPS redirect URI causes the state cookie to be Secure;
    # use an HTTPS test origin so the browser client sends it on callback.
    client = TestClient(app, base_url="https://elara.example.test", follow_redirects=False)
    start = client.get("/v1/auth/google/start")
    oauth_query = parse_qs(urlparse(start.headers["location"]).query)
    state = oauth_query["state"][0]
    expected_nonce = oauth_query["nonce"][0]

    rejected = client.get(
        "/v1/auth/google/callback",
        params={"code": "fake-code", "state": state},
    )
    assert rejected.status_code == 401
    assert rejected.json()["detail"] == "Google token nonce mismatch"
    assert "elara_access_token=" not in rejected.headers.get("set-cookie", "")

    # Even a later callback with the correct nonce cannot reuse consumed state.
    identity["nonce"] = expected_nonce
    replay = client.get(
        "/v1/auth/google/callback",
        params={"code": "fake-code", "state": state},
    )
    assert replay.status_code == 400
    assert replay.json()["detail"] == "Invalid or expired OAuth state"


def test_previously_pending_google_user_is_approved_on_verified_signin(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    auth._get_or_create_google_user("admin@example.com", "Admin")
    auth._get_or_create_google_user("member@example.com", "Member")
    connection = auth._connect_users_db()
    try:
        connection.execute(
            "UPDATE users SET account_status='pending' WHERE email='member@example.com'"
        )
        connection.commit()
    finally:
        connection.close()

    verified = auth._get_or_create_google_user("member@example.com", "Member")
    assert verified["account_status"] == "approved"
    assert verified["google_verified"] == 1


def test_dashboard_google_login_has_no_email_otp_step():
    auth_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "auth.js"
    api_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "api.js"
    auth_source = auth_script.read_text(encoding="utf-8")
    api_source = api_script.read_text(encoding="utf-8")
    assert "otp_challenge" not in auth_source
    assert "elara-otp-form" not in auth_source
    assert "googleVerifyOTP" not in api_source
    assert 'window.location.assign("/v1/auth/google/start")' in auth_source


def test_guest_creation_is_disabled_by_default(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("ELARA_GUEST_ACCESS_ENABLED", raising=False)
    app = FastAPI()
    auth.register_routes(app)
    response = TestClient(app).post("/v1/auth/guest")
    assert response.status_code == 404
    assert response.json()["detail"] == "Guest access is disabled. Sign in with Google."


def test_guest_creation_waits_for_verified_owner_provider(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_GUEST_ACCESS_ENABLED", "true")
    app = FastAPI()
    auth.register_routes(app)

    class UnverifiedProviderStore:
        def list_providers(self):
            return ["gemini"]

        def get_provider(self, name):
            return {"api_key": "test-key", "_elara_connection_verified": False}

    app.state.central_provider_store = UnverifiedProviderStore()
    response = TestClient(app).post("/v1/auth/guest")
    assert response.status_code == 423
    assert "owner completes AI provider setup" in response.json()["detail"]


def test_google_oauth_links_existing_guest_and_preserves_guest_data_owner(tmp_path, monkeypatch):
    import pytest
    from fastapi import HTTPException
    import requests
    from urllib.parse import parse_qs, urlparse
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_GUEST_ACCESS_ENABLED", "true")
    monkeypatch.setenv("ELARA_JWT_SECRET", "oauth-guest-link-secret-long-enough")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "elara-test-client")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_SECRET", "elara-test-secret")
    monkeypatch.setenv(
        "ELARA_GOOGLE_REDIRECT_URI",
        "https://elara.example.test/v1/auth/google/callback",
    )
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    identity = {"nonce": ""}

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: FakeResponse({"id_token": "verified-google-id-token"}),
    )
    monkeypatch.setattr(
        requests,
        "get",
        lambda *args, **kwargs: FakeResponse({
            "aud": "elara-test-client",
            "iss": "https://accounts.google.com",
            "exp": str(int(__import__("time").time()) + 600),
            "email": "guest-owner@example.com",
            "email_verified": "true",
            "nonce": identity["nonce"],
        }),
    )

    app = FastAPI()
    auth.register_routes(app)

    class VerifiedProviderStore:
        def list_providers(self):
            return ["gemini"]

        def get_provider(self, provider_name):
            return {"_elara_connection_verified": True}

    app.state.central_provider_store = VerifiedProviderStore()
    register_google_auth_routes(app)
    client = TestClient(app, base_url="https://elara.example.test", follow_redirects=False)

    guest = client.post("/v1/auth/guest")
    assert guest.status_code == 201
    guest_id = guest.json()["user_id"]
    old_guest_token = client.cookies.get("elara_access_token")

    start = client.get("/v1/auth/google/start")
    oauth_query = parse_qs(urlparse(start.headers["location"]).query)
    state = oauth_query["state"][0]
    identity["nonce"] = oauth_query["nonce"][0]

    callback = client.get(
        "/v1/auth/google/callback",
        params={"code": "oauth-code", "state": state},
    )
    assert callback.status_code == 303
    assert callback.headers["location"] == "/ui/"

    linked_token = client.cookies.get("elara_access_token")
    linked_claims = auth.validate_active_user_claims(
        auth._decode_access_token(linked_token)
    )
    assert linked_claims["identity_type"] == "guest_linked"
    assert linked_claims["sub"] == guest_id
    assert linked_claims["email"] == "guest-owner@example.com"

    with pytest.raises(HTTPException) as revoked:
        auth.validate_active_user_claims(auth._decode_access_token(old_guest_token))
    assert revoked.value.status_code == 401

    current = client.get("/v1/auth/me")
    assert current.status_code == 200
    assert current.json()["identity_type"] == "guest_linked"
    assert current.json()["email"] == "guest-owner@example.com"



def test_dashboard_gate_requires_verified_provider_before_unlock():
    auth_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "auth.js"
    api_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "api.js"
    auth_source = auth_script.read_text(encoding="utf-8")
    api_source = api_script.read_text(encoding="utf-8")
    assert "getSetupReadiness()" in auth_source
    assert 'readiness.ready' in auth_source
    assert 'readiness.role === "admin"' in auth_source
    assert "showProviderSetup()" in auth_source
    assert "testCentralProvider(provider)" in auth_source
    assert 'field("elara-model", "Model", "text", "Model name")' in auth_source
    assert 'config = { url: value("elara-url"), model: value("elara-model") }' in auth_source
    assert '"/v1/setup/readiness"' in api_source
    assert '"/test"' in api_source
    assert 'resolveReady(false)' in auth_source
    assert 'resolveReady(true)' in auth_source



def test_google_oauth_cancellation_redirects_back_to_signin(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "test-client")
    monkeypatch.setenv("ELARA_GOOGLE_REDIRECT_URI", "https://elara.example.test/v1/auth/google/callback")
    client = _client()
    response = client.get(
        "/v1/auth/google/callback",
        params={"error": "access_denied"},
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/ui/?auth_error=google_cancelled"
    assert "elara_oauth_state" in response.headers.get("set-cookie", "")


def test_first_google_account_becomes_admin_when_only_legacy_local_admin_exists(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    connection = auth._connect_users_db()
    try:
        connection.execute(
            """INSERT INTO users
               (email, password, role, name, created_at, password_change_required,
                migrated_from_default, account_status, google_verified)
               VALUES (?, ?, ?, ?, ?, 0, 0, 'approved', 0)""",
            ("legacy@example.com", "hashed-placeholder", "admin", "Legacy", "2026-01-01T00:00:00+00:00"),
        )
        connection.commit()
    finally:
        connection.close()
    first_google = auth._get_or_create_google_user("first-google@example.com", "First")
    assert first_google["role"] == "admin"
    connection = auth._connect_users_db()
    try:
        legacy_role = connection.execute(
            "SELECT role FROM users WHERE email='legacy@example.com'"
        ).fetchone()["role"]
    finally:
        connection.close()
    assert legacy_role == "reader"


def test_dashboard_html_starts_hidden_before_authentication():
    ui_index = Path(__file__).resolve().parents[2] / "ui" / "index.html"
    source = ui_index.read_text(encoding="utf-8")
    assert '<div class="app" role="application" aria-label="ELARA Command Center" hidden>' in source


def test_first_google_signin_promotes_existing_reader_when_no_verified_admin(monkeypatch, tmp_path):
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})
    connection = auth._connect_users_db()
    try:
        connection.execute(
            """INSERT INTO users
               (email, password, role, name, created_at, password_change_required,
                migrated_from_default, account_status, google_verified)
               VALUES (?, ?, ?, ?, ?, 0, 0, 'approved', 0)""",
            ("legacy-reader@example.com", "hashed-placeholder", "reader", "Legacy Reader",
             "2026-01-01T00:00:00+00:00"),
        )
        connection.commit()
    finally:
        connection.close()

    first_google = auth._get_or_create_google_user("legacy-reader@example.com", "Legacy Reader")

    assert first_google["role"] == "admin"
    assert first_google["google_verified"] == 1
    connection = auth._connect_users_db()
    try:
        stored = connection.execute(
            "SELECT role, google_verified FROM users WHERE email='legacy-reader@example.com'"
        ).fetchone()
    finally:
        connection.close()
    assert stored["role"] == "admin"
    assert stored["google_verified"] == 1


def test_main_dashboard_initialization_waits_for_auth_readiness():
    main_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "main.js"
    source = main_script.read_text(encoding="utf-8")
    init_start = source.index("async function init()")
    init_end = source.index("// Run on DOM ready", init_start)
    init_source = source[init_start:init_end]
    readiness_guard = "const authenticated = await window.ELARA_AUTH_READY;"
    assert readiness_guard in init_source
    assert "if (!authenticated) return;" in init_source
    guard_position = init_source.index("if (!authenticated) return;")
    for protected_startup in ("Settings.load();", "connectWS();", 'navigate("dashboard");'):
        assert init_source.index(protected_startup) > guard_position


def test_first_admin_ui_requires_provider_save_and_real_test_before_unlock():
    auth_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "auth.js"
    source = auth_script.read_text(encoding="utf-8")
    setup = source.split("function showProviderSetup()", 1)[1].split("async function init()", 1)[0]

    for provider in ("gemini", "freellm", "magnitude", "ollama"):
        assert f'<option value="{provider}">' in setup

    save_at = setup.index("await api.saveCentralProvider(provider, config)")
    test_at = setup.index("await api.testCentralProvider(provider)")
    reload_at = setup.index("window.location.reload()")
    assert save_at < test_at < reload_at
    assert "Connection verified. Opening ELARA..." in setup


def test_auth_ui_only_unhides_dashboard_after_server_reports_ready():
    auth_script = Path(__file__).resolve().parents[2] / "ui" / "scripts" / "auth.js"
    source = auth_script.read_text(encoding="utf-8")
    ready_branch = source.split("if (readiness.ready)", 1)[1].split("} else if (readiness.role === \"admin\")", 1)[0]

    assert 'if (app) app.hidden = false;' in ready_branch
    assert "showProviderSetup();" in source
    assert "showWaitingForAdmin();" in source



def test_google_callback_verifies_nonce_and_disables_token_endpoint_redirects(
    monkeypatch, tmp_path
):
    import time
    from urllib.parse import parse_qs, urlparse

    import requests
    from elara.api import auth_routes as auth

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-google-callback")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "test-client")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv(
        "ELARA_GOOGLE_REDIRECT_URI",
        "http://testserver/v1/auth/google/callback",
    )
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})

    client = _client()
    start = client.get("/v1/auth/google/start")
    params = parse_qs(urlparse(start.headers["location"]).query)
    state = params["state"][0]
    nonce = params["nonce"][0]
    calls = {}

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_post(url, *, data, timeout, allow_redirects):
        calls["post"] = {
            "url": url,
            "data": data,
            "timeout": timeout,
            "allow_redirects": allow_redirects,
        }
        return FakeResponse({"id_token": "signed-google-id-token"})

    def fake_get(url, *, params, timeout, allow_redirects):
        calls["get"] = {
            "url": url,
            "params": params,
            "timeout": timeout,
            "allow_redirects": allow_redirects,
        }
        return FakeResponse({
            "aud": "test-client",
            "nonce": nonce,
            "iss": "https://accounts.google.com",
            "exp": str(int(time.time()) + 300),
            "email": "first@example.com",
            "email_verified": "true",
        })

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr(requests, "get", fake_get)

    response = client.get(
        "/v1/auth/google/callback",
        params={"code": "authorization-code", "state": state},
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/ui/"
    assert calls["post"]["allow_redirects"] is False
    assert calls["get"]["allow_redirects"] is False
    claims = auth._decode_access_token(response.cookies["elara_access_token"])
    assert claims["sub"] == "first@example.com"
    assert claims["role"] == "admin"
