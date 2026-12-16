"""Security tests for account-bound Google Drive OAuth credentials."""
from __future__ import annotations

import hashlib
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api import auth_routes
from elara.api.google_drive_backup_routes import register_routes


def _setup(monkeypatch, tmp_path, email="owner@example.com"):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-drive-oauth-jwt-secret-long-enough")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv(
        "ELARA_GOOGLE_DRIVE_REDIRECT_URI",
        "http://testserver/v1/account/backup/google/callback",
    )
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    auth_routes._get_or_create_google_user(email, "Owner")
    token = auth_routes._create_access_token(email, "admin")
    app = FastAPI()
    register_routes(app)
    return TestClient(app, follow_redirects=False), {
        "Authorization": f"Bearer {token}"
    }


def test_drive_oauth_start_requests_incremental_offline_drive_file_scope(monkeypatch, tmp_path):
    client, headers = _setup(monkeypatch, tmp_path)
    response = client.get("/v1/account/backup/google/start", headers=headers)
    assert response.status_code == 302
    params = parse_qs(urlparse(response.headers["location"]).query)
    assert params["scope"] == ["openid email https://www.googleapis.com/auth/drive.file"]
    assert params["access_type"] == ["offline"]
    assert params["include_granted_scopes"] == ["true"]
    assert params["prompt"] == ["consent select_account"]
    assert response.headers["set-cookie"].startswith("elara_drive_oauth_state=")


def test_auto_approved_google_member_can_access_own_drive_backup_status(monkeypatch, tmp_path):
    client, _ = _setup(monkeypatch, tmp_path)
    auth_routes._get_or_create_google_user("pending@example.com", "Pending")
    member_token = auth_routes._create_access_token("pending@example.com", "reader")
    response = client.get(
        "/v1/account/backup/google/status",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert response.status_code == 200
    assert response.json() == {"connected": False, "google_email": None}


def test_drive_callback_binds_google_identity_and_stores_refresh_token_encrypted(
    monkeypatch, tmp_path
):
    from elara.security.keyring import KeyringManager
    import elara.api.google_drive_backup_routes as drive_routes

    client, headers = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        drive_routes,
        "create_keyring_manager",
        lambda: KeyringManager(
            config_dir=tmp_path / "keyring",
            prefer_fallback=True,
        ),
    )
    drive_routes._VAULTS.clear()

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    monkeypatch.setattr(
        drive_routes.requests,
        "post",
        lambda *args, **kwargs: FakeResponse({
            "id_token": "signed-id-token",
            "scope": "openid email https://www.googleapis.com/auth/drive.file",
            "refresh_token": "google-refresh-token-secret",
        }),
    )
    monkeypatch.setattr(
        drive_routes.requests,
        "get",
        lambda *args, **kwargs: FakeResponse({
            "aud": "test-client-id",
            "iss": "https://accounts.google.com",
            "exp": "4102444800",
            "email": "owner@example.com",
            "email_verified": True,
        }),
    )

    start = client.get("/v1/account/backup/google/start", headers=headers)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    callback = client.get(
        "/v1/account/backup/google/callback",
        params={"code": "authorization-code", "state": state},
    )
    assert callback.status_code == 303
    assert callback.headers["location"] == "/ui/?drive_backup=connected"

    # The same state is one-time: replaying the callback must be rejected.
    replay = client.get(
        "/v1/account/backup/google/callback",
        params={"code": "authorization-code", "state": state},
    )
    assert replay.status_code == 400

    status = client.get("/v1/account/backup/google/status", headers=headers)
    assert status.status_code == 200
    assert status.json() == {
        "connected": True,
        "google_email": "owner@example.com",
    }

    vault_path = (
        tmp_path / "data" / "users"
        / drive_routes.account_directory_key("owner@example.com")
        / "google_drive.vault"
    )
    assert vault_path.is_file()
    assert b"google-refresh-token-secret" not in vault_path.read_bytes()


def test_drive_callback_rejects_a_different_google_account(monkeypatch, tmp_path):
    import elara.api.google_drive_backup_routes as drive_routes

    client, headers = _setup(monkeypatch, tmp_path)

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "id_token": "signed-id-token",
                "scope": "openid email https://www.googleapis.com/auth/drive.file",
                "refresh_token": "must-not-be-stored",
            }

    monkeypatch.setattr(drive_routes.requests, "post", lambda *a, **k: FakeResponse())
    monkeypatch.setattr(
        drive_routes.requests,
        "get",
        lambda *a, **k: FakeResponseWithIdentity({
            "aud": "test-client-id",
            "iss": "accounts.google.com",
            "exp": "4102444800",
            "email": "attacker@example.com",
            "email_verified": True,
        }),
    )
    start = client.get("/v1/account/backup/google/start", headers=headers)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    response = client.get(
        "/v1/account/backup/google/callback",
        params={"code": "authorization-code", "state": state},
    )
    assert response.status_code == 401
    assert "google-refresh-token" not in str(response.json())


class FakeResponseWithIdentity:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_drive_disconnect_removes_only_current_accounts_token(monkeypatch, tmp_path):
    from elara.security.keyring import KeyringManager
    import elara.api.google_drive_backup_routes as drive_routes

    client, headers = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        drive_routes,
        "create_keyring_manager",
        lambda: KeyringManager(
            config_dir=tmp_path / "keyring",
            prefer_fallback=True,
        ),
    )
    drive_routes._VAULTS.clear()
    drive_routes._store_refresh_token(
        "owner@example.com", "owner@example.com", "refresh-token"
    )
    drive_routes._store_refresh_token(
        "another@example.com", "another@example.com", "other-token"
    )
    response = client.post(
        "/v1/account/backup/google/disconnect",
        headers=headers,
    )
    assert response.status_code == 200
    assert drive_routes._get_refresh_token("owner@example.com") is None
    assert drive_routes._get_refresh_token("another@example.com") == "other-token"



def test_settings_exposes_google_drive_connection_controls():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    html = (root / "ui" / "index.html").read_text(encoding="utf-8")
    script = (root / "ui" / "scripts" / "main.js").read_text(encoding="utf-8")
    api = (root / "ui" / "scripts" / "api.js").read_text(encoding="utf-8")
    assert 'data-category="backups"' in html
    assert 'id="btnGoogleDriveConnect"' in html
    assert 'id="btnGoogleDriveDisconnect"' in html
    assert "loadGoogleDriveBackupStatus" in script
    assert "startGoogleDriveBackupConnection" in api


def test_drive_oauth_start_prunes_expired_states_but_keeps_live_states(monkeypatch, tmp_path):
    import elara.api.google_drive_backup_routes as drive_routes

    client, headers = _setup(monkeypatch, tmp_path)
    # Initialize the state table, then seed one expired and one live entry.
    client.get("/v1/account/backup/google/start", headers=headers)
    expired_hash = hashlib.sha256(b"expired-state").hexdigest()
    live_hash = hashlib.sha256(b"live-state").hexdigest()
    connection = auth_routes._connect_users_db()
    try:
        connection.execute(
            "INSERT INTO drive_oauth_states(state_hash, owner_id, expected_email, expires_at) VALUES (?, ?, ?, ?)",
            (expired_hash, "owner@example.com", "owner@example.com", 1),
        )
        connection.execute(
            "INSERT INTO drive_oauth_states(state_hash, owner_id, expected_email, expires_at) VALUES (?, ?, ?, ?)",
            (live_hash, "owner@example.com", "owner@example.com", 4102444800),
        )
        connection.commit()
    finally:
        connection.close()

    response = client.get("/v1/account/backup/google/start", headers=headers)
    assert response.status_code == 302
    connection = auth_routes._connect_users_db()
    try:
        remaining = {
            row["state_hash"]
            for row in connection.execute("SELECT state_hash FROM drive_oauth_states")
        }
    finally:
        connection.close()
    assert expired_hash not in remaining
    assert live_hash in remaining


def test_drive_oauth_callback_rejects_expired_state(monkeypatch, tmp_path):
    client, headers = _setup(monkeypatch, tmp_path)
    start = client.get("/v1/account/backup/google/start", headers=headers)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    digest = hashlib.sha256(state.encode()).hexdigest()
    connection = auth_routes._connect_users_db()
    try:
        connection.execute(
            "UPDATE drive_oauth_states SET expires_at=1 WHERE state_hash=?",
            (digest,),
        )
        connection.commit()
    finally:
        connection.close()

    response = client.get(
        "/v1/account/backup/google/callback",
        params={"code": "authorization-code", "state": state},
    )
    assert response.status_code == 400
    assert "expired" in response.json()["detail"]


def test_drive_oauth_cookie_mismatch_does_not_consume_valid_state(monkeypatch, tmp_path):
    import elara.api.google_drive_backup_routes as drive_routes

    client, headers = _setup(monkeypatch, tmp_path)
    start = client.get("/v1/account/backup/google/start", headers=headers)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    digest = hashlib.sha256(state.encode()).hexdigest()

    rejected = client.get(
        "/v1/account/backup/google/callback",
        params={"code": "authorization-code", "state": state},
        cookies={drive_routes._STATE_COOKIE: "incorrect-cookie-value"},
    )
    assert rejected.status_code == 400
    assert "does not match" in rejected.json()["detail"]

    connection = auth_routes._connect_users_db()
    try:
        row = connection.execute(
            "SELECT owner_id FROM drive_oauth_states WHERE state_hash=?",
            (digest,),
        ).fetchone()
    finally:
        connection.close()
    assert row is not None
    assert row["owner_id"] == "owner@example.com"

    # The legitimate browser still has the original cookie and can complete
    # the state validation; token exchange is intentionally not reached here.
    assert client.cookies.get(drive_routes._STATE_COOKIE) == digest

