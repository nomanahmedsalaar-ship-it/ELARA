"""Authorization and secret-redaction tests for central provider routes."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api.central_provider_routes import register_routes
from elara.api import auth_routes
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


def _client(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-secret-that-is-long-enough")
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    app = FastAPI()
    store = FakeStore()
    register_routes(app, store)
    return TestClient(app), store


def _headers(role):
    auth_routes._get_or_create_google_user("person@example.com", "Person")
    connection = auth_routes._connect_users_db()
    try:
        connection.execute(
            "UPDATE users SET role=?, account_status='approved' WHERE email='person@example.com'",
            (role,),
        )
        connection.commit()
    finally:
        connection.close()
    with auth_routes._users_lock:
        auth_routes._users["person@example.com"]["role"] = role
        auth_routes._users["person@example.com"]["account_status"] = "approved"
    return {"Authorization": f"Bearer {_create_access_token('person@example.com', role)}"}


def test_provider_routes_reject_non_admin_and_unauthenticated(monkeypatch, tmp_path):
    client, _ = _client(monkeypatch, tmp_path)
    assert client.get("/v1/admin/provider").status_code == 401
    assert client.get("/v1/admin/provider", headers=_headers("reader")).status_code == 403
    assert client.put(
        "/v1/admin/provider/gemini",
        json={"config": {"api_key": "secret"}},
        headers=_headers("editor"),
    ).status_code == 403


def test_admin_can_configure_shared_provider_without_secret_readback(monkeypatch, tmp_path):
    client, store = _client(monkeypatch, tmp_path)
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


def test_admin_can_remove_shared_provider(monkeypatch, tmp_path):
    client, store = _client(monkeypatch, tmp_path)
    store.set_provider("gemini", {"api_key": "secret"})
    response = client.delete("/v1/admin/provider/gemini", headers=_headers("admin"))
    assert response.status_code == 200
    assert response.json()["deleted"] is True
    assert store.list_providers() == []
