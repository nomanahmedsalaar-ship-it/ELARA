"""Regression tests for browser HttpOnly session cookies and revocation."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api import auth_routes


def test_browser_login_cookie_and_logout_revokes_session(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "browser-cookie-test-secret")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})

    app = FastAPI()
    auth_routes.register_routes(app)
    with TestClient(app) as client:
        registered = client.post(
            "/v1/auth/register",
            json={"email": "cookie@example.com", "password": "Strong!Pass123"},
        )
        assert registered.status_code == 201
        cookie = registered.cookies.get("elara_access_token")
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

    app = FastAPI()
    auth_routes.register_routes(app)
    with TestClient(app, base_url="https://elara.test") as client:
        client.post(
            "/v1/auth/register",
            json={"email": "secure@example.com", "password": "Strong!Pass123"},
        )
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

    app = FastAPI()
    auth_routes.register_routes(app)
    with TestClient(app) as client:
        first = client.post(
            "/v1/auth/register",
            json={"email": "first-admin@example.com", "password": "Strong!Pass123"},
        )
        assert first.status_code == 201
        assert first.json()["role"] == "admin"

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
