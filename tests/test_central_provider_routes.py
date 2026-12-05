"""Authorization and secret-redaction tests for central provider routes."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api.central_provider_routes import register_routes
from elara.api.auth_routes import _create_access_token


class FakeStore:
    def __init__(self):
        self.configured = {}
    def list_providers(self):
        return sorted(self.configured)
    def set_provider(self, provider, config):
        self.configured[provider] = dict(config)
    def delete_provider(self, provider):
        return self.configured.pop(provider, None) is not None


def _client(monkeypatch):
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-secret-that-is-long-enough")
    app = FastAPI()
    store = FakeStore()
    register_routes(app, store)
    return TestClient(app), store


def _headers(role):
    return {"Authorization": f"Bearer {_create_access_token('person@example.com', role)}"}


def test_provider_routes_reject_non_admin_and_unauthenticated(monkeypatch):
    client, _ = _client(monkeypatch)
    assert client.get("/v1/admin/provider").status_code == 401
    assert client.get("/v1/admin/provider", headers=_headers("reader")).status_code == 403
    assert client.put(
        "/v1/admin/provider/gemini",
        json={"config": {"api_key": "secret"}},
        headers=_headers("editor"),
    ).status_code == 403


def test_admin_can_configure_shared_provider_without_secret_readback(monkeypatch):
    client, store = _client(monkeypatch)
    response = client.put(
        "/v1/admin/provider/gemini",
        json={"config": {"api_key": "top-secret", "model": "gemini-flash"}},
        headers=_headers("admin"),
    )
    assert response.status_code == 200
    assert store.configured["gemini"]["api_key"] == "top-secret"

    status = client.get("/v1/admin/provider", headers=_headers("admin"))
    assert status.status_code == 200
    assert status.json() == {
        "configured_providers": ["gemini"],
        "has_provider": True,
        "secrets_exposed": False,
    }
    assert "top-secret" not in status.text


def test_admin_can_remove_shared_provider(monkeypatch):
    client, store = _client(monkeypatch)
    store.set_provider("gemini", {"api_key": "secret"})
    response = client.delete("/v1/admin/provider/gemini", headers=_headers("admin"))
    assert response.status_code == 200
    assert response.json()["deleted"] is True
    assert store.list_providers() == []
