"""Regression tests for browser HttpOnly session cookies and revocation."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api import auth_routes


def test_browser_login_cookie_and_logout_revokes_session(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "browser-cookie-test-secret")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})

    user = auth_routes._get_or_create_google_user("cookie@example.com", "Cookie User")
    user["password"] = auth_routes._hash_password("Strong!Pass123")
    auth_routes._persist_user(user)

    app = FastAPI()
    auth_routes.register_routes(app)
    with TestClient(app) as client:
        login = client.post(
            "/v1/auth/login",
            json={"email": "cookie@example.com", "password": "Strong!Pass123"},
        )
        assert login.status_code == 200
        cookie = login.cookies.get("elara_access_token")
        assert cookie
        set_cookie = registered.headers.get("set-cookie", "").lower()
        assert "httponly" in set_cookie
        assert "samesite=strict" in set_cookie
        assert "secure" not in set_cookie  # local HTTP/LAN development remains usable

        # Browser cookie alone is sufficient; JavaScript never needs the token.
        client.cookies.set("elara_access_token", cookie)
        me = client.get("/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "cookie@example.com"

        rejected = client.post(
            "/v1/auth/logout",
            headers={"Origin": "https://attacker.example"},
        )
        assert rejected.status_code == 403

        missing_origin = client.post("/v1/auth/logout")
        assert missing_origin.status_code == 403

        logged_out = client.post(
            "/v1/auth/logout",
            headers={"Origin": "http://testserver"},
        )
        assert logged_out.status_code == 200
        assert "elara_access_token" in logged_out.headers.get("set-cookie", "")
        assert client.get("/v1/auth/me").status_code == 401


def test_login_sets_secure_cookie_on_https(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "browser-cookie-test-secret")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    auth_routes._users.clear()

    user = auth_routes._get_or_create_google_user("secure@example.com", "Secure User")
    user["password"] = auth_routes._hash_password("Strong!Pass123")
    auth_routes._persist_user(user)

    app = FastAPI()
    auth_routes.register_routes(app)
    with TestClient(app, base_url="https://elara.test") as client:
        login = client.post(
            "/v1/auth/login",
            json={"email": "secure@example.com", "password": "Strong!Pass123"},
        )
        assert login.status_code == 200
        assert "secure" in login.headers.get("set-cookie", "").lower()


def test_admin_cookie_registration_requires_same_origin(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "browser-cookie-test-secret")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})

    admin = auth_routes._get_or_create_google_user("first-admin@example.com", "First Admin")
    assert admin["role"] == "admin"

    app = FastAPI()
    auth_routes.register_routes(app)
    with TestClient(app) as client:
        token = auth_routes._create_access_token("first-admin@example.com", "admin")
        client.cookies.set("elara_access_token", token)

        blocked = client.post(
            "/v1/auth/register",
            headers={"Origin": "https://attacker.example"},
            json={
                "email": "attacker-created@example.com",
                "password": "Strong!Pass123",
                "role": "admin",
            },
        )
        assert blocked.status_code == 403

        allowed = client.post(
            "/v1/auth/register",
            headers={"Origin": "http://testserver"},
            json={
                "email": "approved-member@example.com",
                "password": "Strong!Pass123",
                "role": "editor",
            },
        )
        assert allowed.status_code == 201
        assert allowed.json()["role"] == "editor"
