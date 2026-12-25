"""API tests: no default admin seed; admin registration blocked without auth."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from elara.api import auth_routes  # noqa: E402
from elara.api.auth_routes import (  # noqa: E402
    _users,
    _users_lock,
    _verify_password,
)

ROOT = Path(__file__).resolve().parents[2]
ELARA_JWT_SECRET = os.environ["ELARA_JWT_SECRET"]


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------

def _seed_admin(email: str, password: str, **extra: object) -> None:
    """Insert a real admin user into the in-memory store."""
    with _users_lock:
        _users[email] = {
            "email": email,
            "password": auth_routes._hash_password(password),
            "role": "admin",
            "name": email.split("@")[0].title(),
            "created_at": "2026-01-01T00:00:00+00:00",
            **extra,
        }


@pytest.fixture(scope="session")
def app():
    app = FastAPI()
    auth_routes.register_routes(app)
    return app


@pytest.fixture(scope="session")
def api_client(app):
    """A session-scoped TestClient so the ASGI portal survives the whole
    test session (the stock per-test TestClient closes its portal on
    teardown and breaks later tests in the same process)."""
    with TestClient(app) as client:
        yield client


# ---------------------------------------------------------------------------
# A1 — no default admin at import time
# ---------------------------------------------------------------------------

def test_no_default_admin_at_import():
    # imported above -> _users is an empty dict, nothing was seeded
    assert _users == {}


# ---------------------------------------------------------------------------
# A2 — password registration cannot claim the first administrator role

def test_first_password_registration_requires_verified_google_admin(api_client, tmp_path, monkeypatch):
    """A fresh install reserves its first admin for verified Google OAuth."""
    monkeypatch.setattr(auth_routes, "_users_db_path", lambda: tmp_path / "auth_users.db")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    with _users_lock:
        _users.clear()
    api_client.cookies.clear()

    response = api_client.post(
        "/v1/auth/register",
        json={"email": "password-first@example.com", "password": "Str0ng!Passw0rd"},
    )

    assert response.status_code == 403
    assert "verified Google identity" in response.json()["detail"]
    connection = auth_routes._connect_users_db()
    try:
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    finally:
        connection.close()

    verified_google_user = auth_routes._get_or_create_google_user(
        "verified-google@example.com", "Verified Google"
    )
    assert verified_google_user["role"] == "admin"
    assert verified_google_user["google_verified"] == 1


# A2b — editor role cannot be self-assigned during public registration
# ---------------------------------------------------------------------------

def test_editor_registration_forbidden_without_auth(api_client, tmp_path, monkeypatch):
    monkeypatch.setattr(auth_routes, "_users_db_path", lambda: tmp_path / "auth_users.db")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    with _users_lock:
        _users.clear()
    api_client.cookies.clear()
    response = api_client.post(
        "/v1/auth/register",
        json={
            "email": "self-promoted-editor@example.com",
            "password": "Str0ng!Passw0rd",
            "role": "editor",
        },
    )
    assert response.status_code == 403
    assert "verified Google identity" in response.json()["detail"]
    assert "self-promoted-editor@example.com" not in _users


# ---------------------------------------------------------------------------
# A3 — admin creation requires an existing admin (registered admin may)
# ---------------------------------------------------------------------------

def test_admin_creation_requires_existing_admin(api_client, tmp_path, monkeypatch):
    monkeypatch.setattr(auth_routes, "_users_db_path", lambda: tmp_path / "auth_users.db")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    with _users_lock:
        _users.clear()
    # The first administrator is created through the verified-Google path.
    admin = auth_routes._get_or_create_google_user("admin@example.com", "Admin")
    assert admin["google_verified"] == 1
    admin_jwt = auth_routes._create_access_token("admin@example.com", "admin")

    response = api_client.post(
        "/v1/auth/register",
        headers={"Authorization": f"Bearer {admin_jwt}"},
        json={
            "email": "newadmin@example.com",
            "password": "Another!Str0ngP4ss",
            "role": "admin",
            "name": "New Admin",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["role"] == "admin"
    assert body["email"] == "newadmin@example.com"

    # the new admin can log in right away
    login2 = api_client.post(
        "/v1/auth/login",
        json={"email": "newadmin@example.com", "password": "Another!Str0ngP4ss"},
    )
    assert login2.status_code == 200
    assert login2.json()["role"] == "admin"


# ---------------------------------------------------------------------------
# A7 — migrated default admin must change password before logging in
# ---------------------------------------------------------------------------

def test_forced_password_change_on_login(api_client):
    # legacy default admin flagged by the migration script
    _seed_admin(
        "admin@elara.local",
        "admin123",
        password_change_required=True,
        migrated_from_default=True,
    )

    response = api_client.post(
        "/v1/auth/login",
        json={"email": "admin@elara.local", "password": "admin123"},
    )
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert "Password change required" in detail
    assert "change-password" in detail

def test_verified_google_account_bootstrap_is_atomic_and_persistent(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    first = auth_routes._get_or_create_google_user(
        "first-google@example.com", "First Google"
    )
    second = auth_routes._get_or_create_google_user(
        "second-google@example.com", "Second Google"
    )

    assert first["role"] == "admin"
    assert second["role"] == "reader"

    connection = auth_routes._connect_users_db()
    try:
        rows = connection.execute(
            "SELECT email, role FROM users ORDER BY email"
        ).fetchall()
    finally:
        connection.close()
    assert [(row["email"], row["role"]) for row in rows] == [
        ("first-google@example.com", "admin"),
        ("second-google@example.com", "reader"),
    ]



def test_concurrent_verified_google_bootstrap_creates_exactly_one_admin(tmp_path, monkeypatch):
    """Parallel first Google sign-ins must not produce multiple administrators."""
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setattr(auth_routes, "_users_db_path", lambda: tmp_path / "auth_users.db")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    with _users_lock:
        _users.clear()

    emails = [f"parallel-{index}@example.com" for index in range(8)]
    with ThreadPoolExecutor(max_workers=len(emails)) as executor:
        users = list(executor.map(
            lambda email: auth_routes._get_or_create_google_user(email, "Parallel User"),
            emails,
        ))

    assert sum(user["role"] == "admin" for user in users) == 1
    connection = auth_routes._connect_users_db()
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM users WHERE role='admin'"
        ).fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == len(emails)
    finally:
        connection.close()
