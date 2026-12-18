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
    def get_provider(self, provider):
        return dict(self.configured[provider]) if provider in self.configured else None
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
    assert client.post(
        "/v1/admin/backup/central-provider",
        json={"passphrase": "correct horse battery"},
        headers=_headers("reader"),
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
        "verified_providers": [],
        "has_provider": False,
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



def test_admin_can_backup_and_restore_only_central_provider_config(monkeypatch, tmp_path):
    from pathlib import Path
    from elara.providers.account_config import (
        AccountProviderConfigStore,
        CentralProviderConfigStore,
    )
    from elara.security.keyring import KeyringManager
    from elara.security.vault import CredentialVault

    def central_store(root: Path, keyring_dir: Path):
        def factory(path: Path) -> CredentialVault:
            return CredentialVault(
                vault_path=path,
                keyring_manager=KeyringManager(
                    config_dir=keyring_dir,
                    prefer_fallback=True,
                ),
            )
        return CentralProviderConfigStore(
            store=AccountProviderConfigStore(root, vault_factory=factory)
        )

    source_root = tmp_path / "source"
    monkeypatch.setenv("ELARA_DATA_DIR", str(source_root))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-secret-that-is-long-enough")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    source_store = central_store(source_root, tmp_path / "source-keyring")
    source_store.set_provider("gemini", {
        "api_key": "central-portable-secret",
        "model": "gemini-2.5-flash",
    })

    from elara.providers.account_config import CENTRAL_PROVIDER_OWNER
    central_dir = (
        source_store._store._root
        / source_store._store._account_key(CENTRAL_PROVIDER_OWNER)
    )
    (central_dir / "server-private.txt").write_text("not part of provider backup", encoding="utf-8")

    source_app = FastAPI()
    register_routes(source_app, source_store)
    source_client = TestClient(source_app)
    admin_headers = _headers("admin")
    response = source_client.post(
        "/v1/admin/backup/central-provider",
        json={"passphrase": "correct horse battery"},
        headers=admin_headers,
    )
    assert response.status_code == 200
    assert b"central-portable-secret" not in response.content
    assert b"not part of provider backup" not in response.content

    target_root = tmp_path / "target"
    target_store = central_store(target_root, tmp_path / "target-keyring")
    from elara.providers.account_config import CENTRAL_PROVIDER_OWNER
    central_key = target_store._store._account_key(CENTRAL_PROVIDER_OWNER)
    target_store._store._vaults[central_key] = object()
    target_app = FastAPI()
    cache_invalidations = []
    register_routes(
        target_app, target_store,
        on_change=lambda: cache_invalidations.append("cleared"),
    )
    target_client = TestClient(target_app)
    restored = target_client.post(
        "/v1/admin/backup/central-provider/restore",
        content=response.content,
        headers={
            **admin_headers,
            "X-Backup-Passphrase": "correct horse battery",
        },
    )

    assert restored.status_code == 200
    assert restored.json()["providers_restored"] == ["gemini"]
    assert central_key not in target_store._store._vaults
    assert target_store.get_provider("gemini") == {
        "api_key": "central-portable-secret",
        "model": "gemini-2.5-flash",
    }
    assert cache_invalidations == ["cleared"]


def test_central_provider_restore_rejects_member_account_archive(monkeypatch, tmp_path):
    from elara.security.account_backup import AccountBackupManager

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "test-secret-that-is-long-enough")
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    member_archive = AccountBackupManager(tmp_path).create_backup(
        "person@example.com", "correct horse battery"
    )

    client, _ = _client(monkeypatch, tmp_path)
    response = client.post(
        "/v1/admin/backup/central-provider/restore",
        content=member_archive,
        headers={
            **_headers("admin"),
            "X-Backup-Passphrase": "correct horse battery",
        },
    )
    assert response.status_code == 422
