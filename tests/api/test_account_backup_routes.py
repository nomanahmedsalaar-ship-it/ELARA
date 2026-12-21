import os

from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api import account_backup_routes


def _client(tmp_path, monkeypatch, identity="alice@example.com", identity_type="google"):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        account_backup_routes,
        "get_current_user",
        lambda request: {"sub": identity, "role": "reader", "identity_type": identity_type},
    )
    app = FastAPI()
    account_backup_routes.register_routes(app)
    return TestClient(app)


def test_authenticated_account_can_download_own_backup(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    manager = account_backup_routes._manager()
    directory = manager.account_path("alice@example.com")
    directory.mkdir(parents=True)
    (directory / "private.txt").write_text("alice only", encoding="utf-8")

    response = client.post(
        "/v1/account/backup",
        json={"passphrase": "correct horse battery"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.elara.account-backup"
    assert response.content.startswith(b"ELARABK1")
    assert b"alice only" not in response.content


def test_restore_endpoint_uses_authenticated_identity(tmp_path, monkeypatch):
    source = account_backup_routes.AccountBackupManager(tmp_path / "source")
    directory = source.account_path("alice@example.com")
    directory.mkdir(parents=True)
    (directory / "private.txt").write_text("alice only", encoding="utf-8")
    archive = source.create_backup("alice@example.com", "correct horse battery")

    client = _client(tmp_path / "target", monkeypatch)
    response = client.post(
        "/v1/account/backup/restore",
        content=archive,
        headers={"X-Backup-Passphrase": "correct horse battery"},
    )
    assert response.status_code == 200
    restored = account_backup_routes._manager().account_path("alice@example.com")
    assert (restored / "private.txt").read_text(encoding="utf-8") == "alice only"
    assert not account_backup_routes._manager().account_path("bob@example.com").exists()


def test_restore_rejects_wrong_account_and_existing_data(tmp_path, monkeypatch):
    source = account_backup_routes.AccountBackupManager(tmp_path / "source")
    directory = source.account_path("alice@example.com")
    directory.mkdir(parents=True)
    (directory / "private.txt").write_text("alice only", encoding="utf-8")
    archive = source.create_backup("alice@example.com", "correct horse battery")

    client = _client(tmp_path / "target", monkeypatch, identity="bob@example.com")
    response = client.post(
        "/v1/account/backup/restore",
        content=archive,
        headers={"X-Backup-Passphrase": "correct horse battery"},
    )
    assert response.status_code == 422
    assert not account_backup_routes._manager().account_path("bob@example.com").exists()


def test_restore_requires_passphrase_and_enforces_size(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    assert client.post("/v1/account/backup/restore", content=b"invalid").status_code == 422
    assert client.post(
        "/v1/account/backup/restore",
        content=b"x" * 64,
        headers={"X-Backup-Passphrase": "correct horse battery"},
    ).status_code == 422



def test_backup_api_round_trips_provider_credentials_portably(tmp_path, monkeypatch):
    from pathlib import Path
    from elara.providers.account_config import AccountProviderConfigStore
    from elara.security.keyring import KeyringManager
    from elara.security.vault import CredentialVault

    def provider_store(root: Path, keyring_dir: Path) -> AccountProviderConfigStore:
        def factory(path: Path) -> CredentialVault:
            return CredentialVault(
                vault_path=path,
                keyring_manager=KeyringManager(
                    config_dir=keyring_dir,
                    prefer_fallback=True,
                ),
            )
        return AccountProviderConfigStore(root, vault_factory=factory)

    owner = "alice@example.com"
    source_root = tmp_path / "source"
    source_store = provider_store(source_root, tmp_path / "source-keyring")
    source_store.set_provider(owner, "gemini", {"api_key": "api-portable-secret"})
    source_manager = account_backup_routes.AccountBackupManager(
        source_root, provider_store=source_store
    )
    monkeypatch.setattr(account_backup_routes, "_manager", lambda: source_manager)
    source_client = _client(source_root, monkeypatch, identity=owner)
    backup = source_client.post(
        "/v1/account/backup",
        json={"passphrase": "correct horse battery"},
    )
    assert backup.status_code == 200

    target_root = tmp_path / "target"
    target_store = provider_store(target_root, tmp_path / "target-keyring")
    target_manager = account_backup_routes.AccountBackupManager(
        target_root, provider_store=target_store
    )
    monkeypatch.setattr(account_backup_routes, "_manager", lambda: target_manager)
    target_client = _client(target_root, monkeypatch, identity=owner)
    restored = target_client.post(
        "/v1/account/backup/restore",
        content=backup.content,
        headers={"X-Backup-Passphrase": "correct horse battery"},
    )

    assert restored.status_code == 200
    assert restored.json()["providers_restored"] == ["gemini"]
    assert target_store.get_provider(owner, "gemini") == {
        "api_key": "api-portable-secret",
    }


def test_unlinked_guest_cannot_inventory_create_or_restore_account_backup(tmp_path, monkeypatch):
    client = _client(
        tmp_path,
        monkeypatch,
        identity="guest-123",
        identity_type="guest",
    )
    assert client.get("/v1/account/backup/inventory").status_code == 403
    assert client.post(
        "/v1/account/backup",
        json={"passphrase": "correct horse battery"},
    ).status_code == 403
    assert client.post(
        "/v1/account/backup/restore",
        content=b"not-a-backup",
        headers={"X-Backup-Passphrase": "correct horse battery"},
    ).status_code == 403



def test_backup_api_round_trips_only_authenticated_owners_browser_chats(tmp_path, monkeypatch):
    from elara.chat.repository import ConversationStore

    owner = "alice@example.com"
    source_root = tmp_path / "source"
    store = ConversationStore(source_root / "conversations.db")
    own = store.create(owner, "Alice's chat")
    store.append_message(owner, own["id"], "user", "Alice API backup transcript")
    other = store.create("bob@example.com", "Bob's chat")
    store.append_message("bob@example.com", other["id"], "user", "Bob must not be exported")

    source_client = _client(source_root, monkeypatch, identity=owner)
    backup = source_client.post(
        "/v1/account/backup",
        json={"passphrase": "correct horse battery"},
    )
    assert backup.status_code == 200
    assert b"Alice API backup transcript" not in backup.content
    assert b"Bob must not be exported" not in backup.content

    target_root = tmp_path / "target"
    target_client = _client(target_root, monkeypatch, identity=owner)
    restored = target_client.post(
        "/v1/account/backup/restore",
        content=backup.content,
        headers={"X-Backup-Passphrase": "correct horse battery"},
    )
    assert restored.status_code == 200
    assert restored.json()["conversations_restored"] == 1
    assert restored.json()["messages_restored"] == 1

    restored_store = ConversationStore(target_root / "conversations.db")
    assert restored_store.list_messages(owner, own["id"])[0]["content"] == "Alice API backup transcript"
    assert restored_store.list_for_owner("bob@example.com") == []


def test_backup_inventory_reports_only_authenticated_owners_chat_counts(tmp_path, monkeypatch):
    from elara.chat.repository import ConversationStore

    owner = "alice@example.com"
    store = ConversationStore(tmp_path / "conversations.db")
    conversation = store.create(owner, "Alice chat")
    store.append_message(owner, conversation["id"], "user", "Alice inventory text")
    bob = store.create("bob@example.com", "Bob chat")
    store.append_message("bob@example.com", bob["id"], "user", "Bob hidden text")

    client = _client(tmp_path, monkeypatch, identity=owner)
    response = client.get("/v1/account/backup/inventory")
    assert response.status_code == 200
    data = response.json()
    assert data["conversations"] == 1
    assert data["messages"] == 1
    assert data["chat_bytes"] > 0
    assert "Bob hidden text" not in response.text