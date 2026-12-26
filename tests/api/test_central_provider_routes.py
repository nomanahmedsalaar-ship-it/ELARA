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
        "has_provider": True,
        "secrets_exposed": False,
    }
    assert secret not in status.text
    assert secret not in saved.text

    deleted = client.delete("/v1/admin/provider/gemini")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert store.list_providers() == []



def test_provider_connection_test_is_admin_only_and_does_not_save_or_expose_secrets(
    tmp_path, monkeypatch
):
    from types import SimpleNamespace

    store = _store(tmp_path)
    role = {"value": "reader"}
    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity(role["value"]),
    )

    class FakeGemini:
        def __init__(self, _settings):
            pass

        def generate(self, request):
            assert "ELARA connection successful" in request.message
            return SimpleNamespace(content="connected", provider="gemini")

    monkeypatch.setattr(central_provider_routes, "GeminiProvider", FakeGemini)
    app = FastAPI()
    central_provider_routes.register_routes(app, store=store)
    client = TestClient(app)
    secret = "provider-secret-never-echo-this"
    payload = {"config": {"api_key": secret, "model": "gemini-test-model"}}

    denied = client.post("/v1/admin/provider/gemini/test", json=payload)
    assert denied.status_code == 403
    assert store.list_providers() == []

    role["value"] = "admin"
    tested = client.post("/v1/admin/provider/gemini/test", json=payload)
    assert tested.status_code == 200
    assert tested.json() == {
        "provider": "gemini",
        "connected": True,
        "model": "gemini-test-model",
        "secrets_exposed": False,
    }
    assert secret not in tested.text
    assert store.list_providers() == []


def test_provider_connection_failure_does_not_echo_provider_exception_or_secret(
    tmp_path, monkeypatch
):
    store = _store(tmp_path)
    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity("admin"),
    )

    class BrokenGemini:
        def __init__(self, _settings):
            pass

        def generate(self, _request):
            raise RuntimeError("authorization failed: leaked-provider-secret")

    monkeypatch.setattr(central_provider_routes, "GeminiProvider", BrokenGemini)
    app = FastAPI()
    central_provider_routes.register_routes(app, store=store)
    client = TestClient(app)
    response = client.post(
        "/v1/admin/provider/gemini/test",
        json={"config": {"api_key": "leaked-provider-secret"}},
    )

    assert response.status_code == 502
    assert "leaked-provider-secret" not in response.text
    assert "authorization failed" not in response.text
    assert store.list_providers() == []
