"""Persistent local guest identity and session isolation tests."""
from __future__ import annotations

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from elara.api import auth_routes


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
