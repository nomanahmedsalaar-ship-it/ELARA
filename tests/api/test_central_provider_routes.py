"""Admin API contract for centrally shared provider credentials."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api import central_provider_routes
from elara.providers.account_config import (
    AccountProviderConfigStore,
    CentralProviderConfigStore,
)
from elara.security.keyring import KeyringManager
from elara.security.vault import CredentialVault


def _identity(role: str) -> dict[str, str]:
    return {"sub": f"{role}@example.com", "role": role}


def _store(tmp_path) -> CentralProviderConfigStore:
    def vault_factory(path):
        return CredentialVault(
            vault_path=path,
            keyring_manager=KeyringManager(
                config_dir=tmp_path / "keyring",
                prefer_fallback=True,
            ),
        )

    account_store = AccountProviderConfigStore(
        tmp_path / "data",
        vault_factory=vault_factory,
    )
    return CentralProviderConfigStore(store=account_store)


def test_central_provider_routes_are_admin_only_and_never_return_secrets(
    tmp_path, monkeypatch
):
    store = _store(tmp_path)
    role = {"value": "reader"}
    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity(role["value"]),
    )

    app = FastAPI()
    central_provider_routes.register_routes(app, store=store)
    client = TestClient(app)

    secret = "test-secret-must-never-be-returned"
    payload = {"config": {"api_key": secret, "model": "gemini-2.5-flash"}}

    assert client.get("/v1/admin/provider").status_code == 403
    assert client.put("/v1/admin/provider/gemini", json=payload).status_code == 403
    assert client.delete("/v1/admin/provider/gemini").status_code == 403
    assert store.list_providers() == []

    role["value"] = "admin"
    saved = client.put("/v1/admin/provider/gemini", json=payload)
    assert saved.status_code == 200
    assert saved.json() == {
        "provider": "gemini",
        "configured": True,
        "secrets_exposed": False,
    }

    status = client.get("/v1/admin/provider")
    assert status.status_code == 200
    assert status.json() == {
        "configured_providers": ["gemini"],
        "verified_providers": [],
        "has_provider": False,
        "secrets_exposed": False,
    }
    assert secret not in status.text
    assert secret not in saved.text

    deleted = client.delete("/v1/admin/provider/gemini")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert store.list_providers() == []



def test_provider_connection_test_requires_admin_and_saved_configuration(
    tmp_path, monkeypatch
):
    store = _store(tmp_path)
    role = {"value": "reader"}
    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity(role["value"]),
    )
    calls = []
    monkeypatch.setattr(
        central_provider_routes,
        "_test_provider_connection",
        lambda provider, config: calls.append((provider, config)),
    )
    app = FastAPI()
    central_provider_routes.register_routes(app, store=store)
    client = TestClient(app)

    assert client.post("/v1/admin/provider/gemini/test").status_code == 403
    assert calls == []

    role["value"] = "admin"
    assert client.post("/v1/admin/provider/gemini/test").status_code == 409
    assert calls == []

    secret = "never-return-this-provider-secret"
    store.set_provider("gemini", {"api_key": secret, "model": "gemini-test"})
    response = client.post("/v1/admin/provider/gemini/test")
    assert response.status_code == 200
    assert response.json() == {
        "provider": "gemini",
        "connected": True,
        "secrets_exposed": False,
    }
    assert secret not in response.text
    assert calls == [("gemini", {"api_key": secret, "model": "gemini-test"})]
    ready = client.get("/v1/admin/provider")
    assert ready.json()["verified_providers"] == ["gemini"]
    assert ready.json()["has_provider"] is True


def test_provider_connection_test_sanitizes_provider_errors(
    tmp_path, monkeypatch
):
    store = _store(tmp_path)
    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity("admin"),
    )
    store.set_provider(
        "gemini",
        {"api_key": "secret-value", "model": "gemini-test"},
    )

    def fail(_provider, _config):
        raise RuntimeError("secret-value leaked by upstream SDK")

    monkeypatch.setattr(
        central_provider_routes,
        "_test_provider_connection",
        fail,
    )
    app = FastAPI()
    central_provider_routes.register_routes(app, store=store)
    response = TestClient(app).post("/v1/admin/provider/gemini/test")

    assert response.status_code == 502
    assert "secret-value" not in response.text
    assert "upstream SDK" not in response.text



def test_setup_readiness_waits_for_verified_provider_and_admin_setup(
    tmp_path, monkeypatch
):
    store = _store(tmp_path)
    identity = {"role": "admin"}
    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity(identity["role"]),
    )
    app = FastAPI()
    central_provider_routes.register_routes(app, store=store)
    client = TestClient(app)

    response = client.get("/v1/setup/readiness")
    assert response.status_code == 200
    assert response.json() == {
        "ready": False,
        "role": "admin",
        "next_step": "configure_provider",
        "verified_providers": [],
        "secrets_exposed": False,
    }

    store.set_provider("gemini", {"api_key": "test-secret"})
    identity["role"] = "reader"
    response = client.get("/v1/setup/readiness")
    assert response.json()["next_step"] == "waiting_for_admin"
    assert response.json()["ready"] is False

    config = store.get_provider("gemini")
    config["_elara_connection_verified"] = True
    store.set_provider("gemini", config)
    response = client.get("/v1/setup/readiness")
    assert response.json()["ready"] is True
    assert response.json()["next_step"] == "ready"
    assert "test-secret" not in response.text


def test_google_first_admin_can_complete_provider_setup_before_readiness_unlock(
    tmp_path, monkeypatch
):
    """Exercise OAuth session -> admin provider save/test -> ready as one flow."""
    import time
    from urllib.parse import parse_qs, urlparse

    import requests
    from elara.api import auth_routes as auth
    from elara.api.google_auth_routes import register_google_auth_routes

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-jwt-secret-for-first-run-integration")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_ID", "elara-integration-client")
    monkeypatch.setenv("ELARA_GOOGLE_CLIENT_SECRET", "elara-integration-secret")
    monkeypatch.setenv(
        "ELARA_GOOGLE_REDIRECT_URI",
        "https://elara.example.test/v1/auth/google/callback",
    )
    monkeypatch.setattr(auth, "_users_loaded", False)
    monkeypatch.setattr(auth, "_users", {})

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    identity = {"nonce": ""}

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: FakeResponse({"id_token": "verified-id-token"}),
    )
    monkeypatch.setattr(
        requests,
        "get",
        lambda *args, **kwargs: FakeResponse({
            "aud": "elara-integration-client",
            "iss": "https://accounts.google.com",
            "exp": str(int(time.time()) + 600),
            "email": "owner@example.com",
            "email_verified": "true",
            "nonce": identity["nonce"],
        }),
    )

    store = _store(tmp_path)
    app = FastAPI()
    auth.register_routes(app)
    register_google_auth_routes(app)
    central_provider_routes.register_routes(app, store=store)
    monkeypatch.setattr(
        central_provider_routes,
        "_test_provider_connection",
        lambda provider, config: None,
    )
    client = TestClient(
        app,
        base_url="https://elara.example.test",
        follow_redirects=False,
        headers={"Origin": "https://elara.example.test"},
    )

    # A fresh browser cannot inspect setup readiness before authenticating.
    assert client.get("/v1/setup/readiness").status_code == 401

    start = client.get("/v1/auth/google/start")
    assert start.status_code == 302
    query = parse_qs(urlparse(start.headers["location"]).query)
    identity["nonce"] = query["nonce"][0]
    callback = client.get(
        "/v1/auth/google/callback",
        params={"code": "owner-code", "state": query["state"][0]},
    )
    assert callback.status_code == 303
    assert callback.headers["location"] == "/ui/"

    session = client.get("/v1/auth/me")
    assert session.status_code == 200
    assert session.json()["email"] == "owner@example.com"
    assert session.json()["role"] == "admin"

    readiness = client.get("/v1/setup/readiness")
    assert readiness.status_code == 200
    assert readiness.json()["ready"] is False
    assert readiness.json()["next_step"] == "configure_provider"

    saved = client.put(
        "/v1/admin/provider/gemini",
        json={"config": {"api_key": "integration-only-secret", "model": "gemini-test"}},
    )
    assert saved.status_code == 200
    assert client.get("/v1/setup/readiness").json()["ready"] is False

    tested = client.post("/v1/admin/provider/gemini/test")
    assert tested.status_code == 200
    assert tested.json()["connected"] is True
    ready = client.get("/v1/setup/readiness")
    assert ready.status_code == 200
    assert ready.json()["ready"] is True
    assert ready.json()["role"] == "admin"
    assert ready.json()["next_step"] == "ready"
    assert "integration-only-secret" not in ready.text
