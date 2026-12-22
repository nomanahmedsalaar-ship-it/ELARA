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

def test_provider_connection_test_is_admin_only_and_does_not_expose_provider_output(
    tmp_path, monkeypatch
):
    store = _store(tmp_path)
    role = {"value": "reader"}
    calls = []

    class FakeResponse:
        content = "ELARA connection successful"

    def test_connection(user_id, provider):
        calls.append((user_id, provider))
        return FakeResponse()

    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity(role["value"]),
    )
    app = FastAPI()
    central_provider_routes.register_routes(
        app, store=store, test_connection=test_connection
    )
    client = TestClient(app)

    assert client.post("/v1/admin/provider/gemini/test").status_code == 403
    assert calls == []

    role["value"] = "admin"
    client.put(
        "/v1/admin/provider/gemini",
        json={"config": {"api_key": "test-secret", "model": "gemini-2.5-flash"}},
    )
    result = client.post("/v1/admin/provider/gemini/test")

    assert result.status_code == 200
    assert result.json() == {
        "provider": "gemini",
        "connected": True,
        "secrets_exposed": False,
    }
    assert calls == [("admin@example.com", "gemini")]
    assert "ELARA connection successful" not in result.text
    assert "test-secret" not in result.text


def test_provider_connection_test_rejects_unconfigured_provider(tmp_path, monkeypatch):
    store = _store(tmp_path)
    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity("admin"),
    )
    app = FastAPI()
    central_provider_routes.register_routes(
        app, store=store, test_connection=lambda *_: None
    )
    result = TestClient(app).post("/v1/admin/provider/gemini/test")

    assert result.status_code == 404

def test_provider_save_and_delete_invalidate_cached_cores(tmp_path, monkeypatch):
    store = _store(tmp_path)
    monkeypatch.setattr(
        central_provider_routes,
        "get_current_user",
        lambda _request: _identity("admin"),
    )
    invalidations = []
    app = FastAPI()
    central_provider_routes.register_routes(
        app, store=store, on_change=lambda: invalidations.append("changed")
    )
    client = TestClient(app)

    saved = client.put(
        "/v1/admin/provider/gemini",
        json={"config": {"api_key": "test-secret"}},
    )
    assert saved.status_code == 200
    assert invalidations == ["changed"]

    deleted = client.delete("/v1/admin/provider/gemini")
    assert deleted.status_code == 200
    assert invalidations == ["changed", "changed"]
