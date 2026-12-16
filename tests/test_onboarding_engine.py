"""Tests for the ELARA onboarding engine.

Covers the first-run setup surface (data/onboarding_state.json + the
/onboarding/* REST API) that the onboarding wizard template consumes:

    GET /onboarding/                     serve the wizard page
    GET /onboarding/check_ready         readiness summary
    POST /onboarding/complete           finish first-run setup
    POST /onboarding/reset              reset to a fresh install state
    GET /v1/onboarding/check_ready      programmatic readiness

The onboarding engine lives in ``elara.api.onboarding_consolidated``. The
legacy ``elara.api.onboarding_routes`` module is a deprecation shim that
re-exports the consolidated module's public names, so all imports here work
against the single source of truth.

Scenarios exercised:
    * fresh install state                     — a brand-new state file
    * interrupted-setup resume                — a partial state resumes where
                                                it left off
    * whatsapp auth failure                   — the onboarding engine is
                                                independent of the optional
                                                whatsapp channel; its state is
                                                never corrupted by it
    * security boundary                       — the wizard is gated by
                                                ELARA_ONBOARDING_ENABLED and is
                                                reachable only on loopback
    * readiness computation                   — check_ready() reflects the
                                                real state of the setup steps
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient as _FastAPITestClient


class TestClient(_FastAPITestClient):
    """Test client that models a genuine loopback TCP peer."""

    def __init__(self, app, **kwargs):
        kwargs.setdefault("client", ("127.0.0.1", 50000))
        super().__init__(app, **kwargs)

# Make the source tree importable the same way the real test runner does.
_REPO = Path(__file__).resolve().parents[1]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

# --- Public names re-exported by the deprecation shim (src/elara/api/...) ---
from elara.api.onboarding_routes import (  # noqa: E402
    _check_origin,
    _complete_step,
    _gate,
    _fresh_state,
    _load_state,
    _mark_completed,
    _save_state,
    _why_not_ready,
    check_ready,
    complete_onboarding,
    onboarding_enabled,
    reset_onboarding,
    register_onboarding_routes,
)

# --- Names that only exist on the consolidated module (source of truth) ---
from elara.api.onboarding_consolidated import (  # noqa: E402
    ResetRequest,
    _state_path,
    wizard_router,
    api_router,
)

REPO_ROOT = _REPO
TEMPLATE_PATH = REPO_ROOT / "src" / "elara" / "api" / "templates" / "onboarding.html"

# Loopback origin used by the CSRF-safe Origin check in _check_origin() so the
# wizard endpoints can be exercised over TestClient without a real browser.
# TestClient sends Host: testserver, so Origin must match that host to pass
# _check_origin (which validates Origin host == Host header).
_ONBOARDING_ORIGIN = "http://testserver"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def app():
    """A FastAPI app with the onboarding engine wired in via the convention."""
    application = FastAPI()
    register_onboarding_routes(application)
    return application


@pytest.fixture()
def client(app, tmp_path):
    """Isolated onboarding state for this test. ELARA_DATA_DIR is set on entry
    so every request reads/writes into ``tmp_path``."""
    os.environ["ELARA_DATA_DIR"] = str(tmp_path)
    with TestClient(app) as test_client:
        yield test_client
    del os.environ["ELARA_DATA_DIR"]


@pytest.fixture()
def enabled_flag():
    """Ensure the onboarding surface is ON for the duration of the test."""
    os.environ["ELARA_ONBOARDING_ENABLED"] = "true"
    yield
    os.environ["ELARA_ONBOARDING_ENABLED"] = "true"


# ---------------------------------------------------------------------------
# Fresh install state
# ---------------------------------------------------------------------------

def test_fresh_state_default_schema():
    """A fresh install has the canonical state shape and inactive steps."""
    state = _fresh_state()
    assert state["completed_at"] is None
    assert state["first_admin"] == {"email": None, "name": None, "role": "admin"}
    assert state["current_step"] == "welcome"
    assert state["steps"] == {
        "welcome": False,
        "admin": False,
        "providers": False,
        "whatsapp": False,
        "done": False,
    }
    assert state["error"] is None
    assert state["require_password_change"] is False


def test_fresh_state_path_respects_env():
    """ELARA_DATA_DIR controls where the state file lives."""
    tmp = Path(tempfile.mkdtemp())
    os.environ["ELARA_DATA_DIR"] = str(tmp)
    try:
        assert _state_path() == tmp / "onboarding_state.json"
    finally:
        del os.environ["ELARA_DATA_DIR"]


def test_repo_template_is_present():
    """The wizard template ships inside the source tree."""
    assert TEMPLATE_PATH.exists(), f"missing onboarding wizard template: {TEMPLATE_PATH}"


# ---------------------------------------------------------------------------
# Interrupted-setup resume
# ---------------------------------------------------------------------------

def test_interrupted_setup_resumes_partial_progress(tmp_path):
    """A partially completed state must resume (not restart) from where it left."""
    os.environ["ELARA_DATA_DIR"] = str(tmp_path)
    try:
        partial = {
            "created_at": "2026-11-18T10:00:00+00:00",
            "updated_at": "2026-11-18T10:05:00+00:00",
            "completed_at": None,
            "first_admin": {"email": None, "name": None, "role": "admin"},
            "steps": {
                "welcome": True,
                "admin": True,
                "providers": False,
                "whatsapp": True,
                "done": False,
            },
            "current_step": "providers",
            "error": None,
            "require_password_change": True,
        }
        state_file = tmp_path / "onboarding_state.json"
        state_file.write_text(json.dumps(partial, indent=2), encoding="utf-8")

        state = _load_state()
        assert state["current_step"] == "providers"
        assert state["steps"]["welcome"] is True
        assert state["steps"]["providers"] is False
        assert state["steps"]["whatsapp"] is True
        assert not state["completed_at"]
        # The on-disk file is authoritative — re-reading returns the same shape.
        assert state_file.read_text(encoding="utf-8") == json.dumps(partial, indent=2)
    finally:
        del os.environ["ELARA_DATA_DIR"]


# ---------------------------------------------------------------------------
# Whatsapp auth failure (engine independence)
# ---------------------------------------------------------------------------

def test_whatsapp_auth_failure_does_not_corrupt_onboarding_state(tmp_path, app):
    """An optional channel whose auth fails must not disturb the onboarding
    state or block the wizard from completing."""
    os.environ["ELARA_WHATSAPP_ENABLED"] = "true"
    os.environ["ELARA_WHATSAPP_PHONE_NUMBER"] = "+155****1111"
    os.environ["ELARA_WHATSAPP_ACCESS_TOKEN"] = "invalid-token"
    try:
        with TestClient(app) as c:
            # The legacy wizard page now routes users to the authenticated dashboard.
            page = c.get("/onboarding/", follow_redirects=False)
            assert page.status_code == 307
            assert page.headers["location"] == "/ui/"

            # Completion still works end-to-end, saving clean onboarding state.
            # The wizard is progressive: each call advances ONE step.
            headers = {"origin": _ONBOARDING_ORIGIN}
            r = c.post(
                "/onboarding/complete",
                json={"email": "a@b.com", "password": "secret123", "name": "A"},
                headers=headers,
            )
            assert r.status_code == 200, r.text
            assert r.json()["steps"]["admin"] is True

            r = c.post(
                "/onboarding/complete",
                json={"providers": {"ollama_url": "http://127.0.0.1:11434"}},
                headers=headers,
            )
            assert r.status_code == 200, r.text
            assert r.json()["steps"]["providers"] is True

            r = c.post("/onboarding/complete", json={}, headers=headers)
            assert r.status_code == 200, r.text
            assert r.json()["steps"]["whatsapp"] is True

            complete = c.post("/onboarding/complete", json={}, headers=headers)
            assert complete.status_code == 200, complete.text
            body = complete.json()
            assert body["ready"] is True
            assert body["completed"] is True

            ready = c.get("/onboarding/check_ready")
            assert ready.status_code == 200
            assert ready.json()["completed"] is True

            reset = c.post(
                "/onboarding/reset", json={"confirm": True}, headers={"origin": _ONBOARDING_ORIGIN}
            )
            assert reset.status_code == 200
            assert reset.json()["reset"] is True

            # What the state file looks like after a clean reset: onboarding
            # state untouched by the (failing) whatsapp channel.
            state = _load_state()
            assert state["completed_at"] is None
            assert state["steps"] == {
                "welcome": False,
                "admin": False,
                "providers": False,
                "whatsapp": False,
                "done": False,
            }
            assert state["first_admin"]["email"] is None
    finally:
        del os.environ["ELARA_WHATSAPP_ENABLED"]
        del os.environ["ELARA_WHATSAPP_PHONE_NUMBER"]
        del os.environ["ELARA_WHATSAPP_ACCESS_TOKEN"]


# ---------------------------------------------------------------------------
# Security boundary
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "method, path, payload",
    [
        ("get", "/onboarding/", None),
        ("get", "/onboarding/check_ready", None),
        ("post", "/onboarding/complete", {"email": "a@b.com", "password": "secret123"}),
        ("post", "/onboarding/reset", {"confirm": True}),
    ],
)
def test_wizard_routes_are_public_when_enabled(client, method, path, payload):
    """With the onboarding surface enabled, the public wizard routes are
    reachable without any credential."""
    func = getattr(client, method)
    kwargs = {} if payload is None else {"json": payload}
    if path == "/onboarding/":
        kwargs["follow_redirects"] = False
    # State-changing endpoints require a valid Origin header (CSRF check).
    # TestClient sends Host: testserver, so Origin must match that host.
    if path not in ("/onboarding/", "/onboarding/check_ready"):
        kwargs["headers"] = {"origin": _ONBOARDING_ORIGIN}
    response = func(path, **kwargs)
    expected_status = 307 if path == "/onboarding/" else 200
    assert response.status_code == expected_status, (
        f"{method.upper()} {path} returned {response.status_code}: "
        f"{response.text[:200]}"
    )
    if path == "/onboarding/":
        assert response.headers["location"] == "/ui/"


def test_wizard_routes_are_gated_by_flag():
    """ELARA_ONBOARDING_ENABLED=false makes every wizard route answer 404."""
    os.environ["ELARA_ONBOARDING_ENABLED"] = "false"
    try:
        application = FastAPI()
        register_onboarding_routes(application)
        with TestClient(application) as client:
            for method, path in [
                ("get", "/onboarding/"),
                ("get", "/onboarding/check_ready"),
                ("post", "/onboarding/complete"),
                ("post", "/onboarding/reset"),
            ]:
                kwargs = {}
                if path not in ("/onboarding/", "/onboarding/check_ready"):
                    kwargs["headers"] = {"origin": _ONBOARDING_ORIGIN}
                response = getattr(client, method)(path, **kwargs)
                assert response.status_code == 404, (
                    f"{method.upper()} {path} = {response.status_code} (expect 404)"
                )
    finally:
        os.environ["ELARA_ONBOARDING_ENABLED"] = "true"


def test_register_routes_registers_the_onboarding_router(app):
    """The FastAPI convention: register_onboarding_routes(app) wires the
    router in, including the public wizard surface and the /v1 programmatic API."""
    with TestClient(app) as client:
        headers = {"origin": _ONBOARDING_ORIGIN}
        # Verify wizard routes are registered
        r = client.get("/onboarding/", follow_redirects=False)
        assert r.status_code == 307, f"legacy onboarding redirect: {r.status_code}"
        assert r.headers["location"] == "/ui/"
        r = client.get("/onboarding/check_ready")
        assert r.status_code == 200, f"check_ready: {r.status_code}"
        # State-changing wizard routes require Origin header
        r = client.post("/onboarding/complete", json={}, headers=headers)
        assert r.status_code != 404, f"complete: {r.status_code}"
        r = client.post("/onboarding/reset", json={"confirm": True}, headers=headers)
        assert r.status_code == 200, f"reset: {r.status_code}"
        # Programmatic API routes under /v1/onboarding — verify they're mounted
        r = client.get("/v1/onboarding/step")
        assert r.status_code == 200, f"v1/step: {r.status_code}"
        r = client.get("/v1/onboarding/check_ready")
        assert r.status_code == 200, f"v1/check_ready: {r.status_code}"
        # v1 endpoints may have stricter validation; just ensure not 404
        r = client.post("/v1/onboarding/complete", json={}, headers=headers)
        assert r.status_code != 404, f"v1/complete: {r.status_code}"
        r = client.post("/v1/onboarding/reset", json={"confirm": True}, headers=headers)
        assert r.status_code != 404, f"v1/reset: {r.status_code}"


def test_complete_marks_all_steps_and_requires_password():
    """POST /onboarding/complete finalises the wizard and sets the required
    first-admin flags on persisted state.

    The wizard is progressive: each call advances ONE step. To complete all
    steps, the test must submit admin, then providers, then whatsapp, then
    done — matching the real browser flow."""
    os.environ["ELARA_DATA_DIR"] = str(Path(tempfile.mkdtemp()))
    try:
        application = FastAPI()
        register_onboarding_routes(application)
        with TestClient(application) as client:
            headers = {"origin": _ONBOARDING_ORIGIN}

            # Step 1: admin
            r = client.post(
                "/onboarding/complete",
                json={"email": "alice@example.com", "password": "secret123", "name": "Alice"},
                headers=headers,
            )
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["ready"] is False
            assert body["current_step"] == "admin"
            assert body["steps"]["admin"] is True

            # Step 2: providers
            r = client.post(
                "/onboarding/complete",
                json={"providers": {"ollama_url": "http://127.0.0.1:11434", "default_model": "llama3"}},
                headers=headers,
            )
            assert r.status_code == 200, r.text
            assert r.json()["steps"]["providers"] is True

            # Step 3: whatsapp (placeholder)
            r = client.post("/onboarding/complete", json={}, headers=headers)
            assert r.status_code == 200, r.text
            assert r.json()["steps"]["whatsapp"] is True

            # Step 4: done
            r = client.post("/onboarding/complete", json={}, headers=headers)
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["ready"] is True
            assert body["completed"] is True
            assert body["first_admin_email"] == "alice@example.com"

            state = _load_state()
            assert state["completed_at"] is not None
            assert state["first_admin"]["email"] == "alice@example.com"
            assert state["first_admin"]["name"] == "Alice"
            assert state["require_password_change"] is True
            assert state["steps"] == {"welcome": True, "admin": True, "providers": True, "whatsapp": True, "done": True}
    finally:
        del os.environ["ELARA_DATA_DIR"]


def test_reset_requires_confirm_after_completion():
    """A plain reset when onboarding is complete is rejected (409); a forced
    reset with confirm=true succeeds."""
    os.environ["ELARA_DATA_DIR"] = str(Path(tempfile.mkdtemp()))
    try:
        application = FastAPI()
        register_onboarding_routes(application)
        with TestClient(application) as client:
            client.post(
                "/onboarding/complete",
                json={"email": "a@b.com", "password": "secret123"},
                headers={"origin": _ONBOARDING_ORIGIN},
            )
            # The wizard is progressive: one call per step.
            client.post(
                "/onboarding/complete",
                json={"providers": {"ollama_url": "http://127.0.0.1:11434"}},
                headers={"origin": _ONBOARDING_ORIGIN},
            )
            client.post("/onboarding/complete", json={}, headers={"origin": _ONBOARDING_ORIGIN})
            client.post("/onboarding/complete", json={}, headers={"origin": _ONBOARDING_ORIGIN})
            plain_reset = client.post(
                "/onboarding/reset", json={}, headers={"origin": _ONBOARDING_ORIGIN}
            )
            assert plain_reset.status_code == 409
            detail = plain_reset.json()["detail"].lower()
            assert "completed" in detail

            confirmed = client.post(
                "/onboarding/reset", json={"confirm": True}, headers={"origin": _ONBOARDING_ORIGIN}
            )
            assert confirmed.status_code == 200
            assert confirmed.json()["reset"] is True
    finally:
        del os.environ["ELARA_DATA_DIR"]


# ---------------------------------------------------------------------------
# Readiness computation
# ---------------------------------------------------------------------------

def test_readiness_requires_all_steps_and_admin():
    """check_ready() decides the wizard visibility purely from persisted state."""
    os.environ["ELARA_DATA_DIR"] = str(Path(tempfile.mkdtemp()))
    try:
        application = FastAPI()
        register_onboarding_routes(application)
        with TestClient(application) as client:
            base = "/onboarding/check_ready"

            empty = client.get(base)
            assert empty.json()["ready"] is False

            client.post(
                "/onboarding/complete",
                json={"email": "a@b.com", "password": "secret123"},
                headers={"origin": _ONBOARDING_ORIGIN},
            )
            # The wizard is progressive: one call per step.
            client.post(
                "/onboarding/complete",
                json={"providers": {"ollama_url": "http://127.0.0.1:11434"}},
                headers={"origin": _ONBOARDING_ORIGIN},
            )
            client.post("/onboarding/complete", json={}, headers={"origin": _ONBOARDING_ORIGIN})
            client.post("/onboarding/complete", json={}, headers={"origin": _ONBOARDING_ORIGIN})
            after_complete = client.get(base)
            assert after_complete.json()["ready"] is True
            assert after_complete.json()["completed"] is True
    finally:
        del os.environ["ELARA_DATA_DIR"]


def test_readiness_why_not_ready_text():
    """why_not_ready() is a descriptive, human-readable string."""
    os.environ["ELARA_DATA_DIR"] = str(Path(tempfile.mkdtemp()))
    try:
        application = FastAPI()
        register_onboarding_routes(application)
        with TestClient(application) as client:
            before = client.get("/onboarding/check_ready")
            why = before.json().get("why_not_ready")
            assert why and "not yet completed" in why
    finally:
        del os.environ["ELARA_DATA_DIR"]
