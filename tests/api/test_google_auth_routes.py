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
