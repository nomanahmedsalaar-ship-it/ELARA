from pathlib import Path

import pytest

from elara.security.account_backup import (
    AccountBackupError,
    AccountBackupManager,
    account_directory_key,
)


def test_backup_manager_defaults_to_platform_data_directory(tmp_path, monkeypatch):
    from elara.paths import get_data_dir

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "elara-data"))
    manager = AccountBackupManager()
    assert manager.root == get_data_dir().resolve()


def test_backup_restore_round_trip_is_account_scoped(tmp_path):
    manager = AccountBackupManager(tmp_path)
    alice = manager.account_path("alice@example.com")
    alice.mkdir(parents=True)
    (alice / "memory.json").write_text('{"notes":["private"]}', encoding="utf-8")
    (alice / "nested").mkdir()
    (alice / "nested" / "session.db").write_bytes(b"session-state")

    archive = manager.create_backup("alice@example.com", "correct horse battery")
    assert archive.startswith(b"ELARABK1")

    restored_manager = AccountBackupManager(tmp_path / "restore")
    result = restored_manager.restore_backup(
        "alice@example.com", "correct horse battery", archive
    )
    assert result["restored"] is True
    restored = restored_manager.account_path("alice@example.com")
    assert (restored / "memory.json").read_text(encoding="utf-8") == '{"notes":["private"]}'
    assert (restored / "nested" / "session.db").read_bytes() == b"session-state"
    assert not restored_manager.account_path("bob@example.com").exists()


def test_wrong_passphrase_and_wrong_account_are_rejected(tmp_path):
    manager = AccountBackupManager(tmp_path)
    path = manager.account_path("alice@example.com")
    path.mkdir(parents=True)
    (path / "data.txt").write_text("private", encoding="utf-8")
    archive = manager.create_backup("alice@example.com", "correct horse battery")

    with pytest.raises(AccountBackupError):
        AccountBackupManager(tmp_path / "bad-pass").restore_backup(
            "alice@example.com", "incorrect horse battery", archive
        )
    with pytest.raises(AccountBackupError):
        AccountBackupManager(tmp_path / "wrong-user").restore_backup(
            "bob@example.com", "correct horse battery", archive
        )


def test_restore_never_overwrites_existing_account_data(tmp_path):
    source = AccountBackupManager(tmp_path / "source")
    path = source.account_path("alice@example.com")
    path.mkdir(parents=True)
    (path / "data.txt").write_text("backup", encoding="utf-8")
    archive = source.create_backup("alice@example.com", "correct horse battery")

    target = AccountBackupManager(tmp_path / "target")
    destination = target.account_path("alice@example.com")
    destination.mkdir(parents=True)
    (destination / "keep.txt").write_text("existing", encoding="utf-8")
    with pytest.raises(AccountBackupError, match="will not overwrite"):
        target.restore_backup("alice@example.com", "correct horse battery", archive)
    assert (destination / "keep.txt").read_text(encoding="utf-8") == "existing"


def test_inventory_exposes_metadata_only(tmp_path):
    manager = AccountBackupManager(tmp_path)
    path = manager.account_path("alice@example.com")
    path.mkdir(parents=True)
    (path / "secret.txt").write_text("not returned", encoding="utf-8")
    inventory = manager.inventory("alice@example.com")
    assert inventory == {
        "account_key": account_directory_key("alice@example.com"),
        "files": 1,
        "bytes": len("not returned"),
        "providers": [],
        "conversations": 0,
        "messages": 0,
        "chat_bytes": 0,
        "whatsapp_repair_required": False,
        "google_drive_reconnect_required": False,
    }
    assert "not returned" not in str(inventory)


def test_backup_requires_strong_passphrase(tmp_path):
    manager = AccountBackupManager(tmp_path)
    with pytest.raises(AccountBackupError, match="at least 12"):
        manager.create_backup("alice@example.com", "short")

def test_backup_rejects_symlinked_users_root(tmp_path):
    manager = AccountBackupManager(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside", encoding="utf-8")
    manager.users_root.symlink_to(outside, target_is_directory=True)

    with pytest.raises(AccountBackupError, match="root cannot be a symlink"):
        manager.inventory("alice@example.com")
    with pytest.raises(AccountBackupError, match="root cannot be a symlink"):
        manager.create_backup("alice@example.com", "correct horse battery")


def test_restore_rejects_duplicate_zip_paths(tmp_path):
    import io
    import json
    import os
    import zipfile
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from elara.security import account_backup as backup_module

    account = "alice@example.com"
    account_key = account_directory_key(account)
    manifest = {
        "format": 1,
        "account_key": account_key,
        "created_at": "2026-12-05T00:00:00+00:00",
        "hash": "sha256",
    }
    archive_buffer = io.BytesIO()
    with pytest.warns(UserWarning, match="Duplicate name"):
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("account/data.txt", "first")
            archive.writestr("account/data.txt", "second")

    salt = os.urandom(backup_module._SALT_BYTES)
    nonce = os.urandom(backup_module._NONCE_BYTES)
    key = AccountBackupManager._derive_key("correct horse battery", salt)
    encrypted = backup_module._MAGIC + salt + nonce + AESGCM(key).encrypt(
        nonce, archive_buffer.getvalue(),
        backup_module._MAGIC + account_key.encode(),
    )

    with pytest.raises(AccountBackupError, match="duplicate archive paths"):
        AccountBackupManager(tmp_path).restore_backup(
            account, "correct horse battery", encrypted
        )



def test_inventory_rejects_symlinked_account_directory(tmp_path):
    manager = AccountBackupManager(tmp_path)
    outside = tmp_path / "outside-account"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside", encoding="utf-8")
    manager.users_root.mkdir(parents=True)
    manager.account_path("alice@example.com").symlink_to(
        outside, target_is_directory=True
    )
    with pytest.raises(AccountBackupError, match="Account data directory cannot be a symlink"):
        manager.inventory("alice@example.com")



def test_portable_provider_backup_reencrypts_on_restore_and_excludes_whatsapp(tmp_path):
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
    source_providers = provider_store(source_root, tmp_path / "source-keyring")
    source_providers.set_provider(owner, "gemini", {
        "api_key": "portable-gemini-secret",
        "model": "gemini-2.5-flash",
    })
    source_account = AccountBackupManager(
        source_root, provider_store=source_providers
    )
    account_dir = source_account.account_path(owner)
    (account_dir / "memory.json").write_text('{"notes":["hello"]}', encoding="utf-8")
    whatsapp_dir = account_dir / "whatsapp"
    whatsapp_dir.mkdir()
    (whatsapp_dir / "session.db").write_bytes(b"live-whatsapp-session-secret")
    (account_dir / "google_drive.vault").write_bytes(b"machine-bound-google-refresh-token-vault")

    source_key = source_providers._vault_for(owner).keyring_manager.ensure_master_key()
    archive = source_account.create_backup(owner, "correct horse battery")
    assert b"portable-gemini-secret" not in archive
    assert b"live-whatsapp-session-secret" not in archive
    assert b"machine-bound-google-refresh-token-vault" not in archive
    assert (account_dir / "providers.vault").read_bytes() not in archive

    target_root = tmp_path / "target"
    target_providers = provider_store(target_root, tmp_path / "target-keyring")
    target_account = AccountBackupManager(
        target_root, provider_store=target_providers
    )
    result = target_account.restore_backup(
        owner, "correct horse battery", archive
    )

    target_key = target_providers._vault_for(owner).keyring_manager.ensure_master_key()
    assert source_key != target_key
    assert target_providers.get_provider(owner, "gemini") == {
        "api_key": "portable-gemini-secret",
        "model": "gemini-2.5-flash",
    }
    restored_dir = target_account.account_path(owner)
    assert (restored_dir / "memory.json").read_text(encoding="utf-8") == '{"notes":["hello"]}'
    assert not (restored_dir / "whatsapp").exists()
    assert result["providers_restored"] == ["gemini"]
    assert result["whatsapp_repair_required"] is True
    assert result["google_drive_reconnect_required"] is True
    assert not (restored_dir / "google_drive.vault").exists()


def test_portable_backup_aborts_if_provider_config_cannot_be_decrypted(tmp_path):
    from elara.providers.account_config import AccountProviderConfigStore
    from elara.security.keyring import KeyringManager
    from elara.security.vault import CredentialVault

    def factory(path: Path) -> CredentialVault:
        return CredentialVault(
            vault_path=path,
            keyring_manager=KeyringManager(
                config_dir=tmp_path / "keyring",
                prefer_fallback=True,
            ),
        )

    root = tmp_path / "source"
    store = AccountProviderConfigStore(root, vault_factory=factory)
    owner = "alice@example.com"
    store.set_provider(owner, "gemini", {"api_key": "secret"})
    vault = store._vault_for(owner)
    vault._entries["elara://provider-config|gemini"].encrypted_password = "not-valid-ciphertext"

    manager = AccountBackupManager(root, provider_store=store)
    with pytest.raises(AccountBackupError, match="Provider credential export failed"):
        manager.create_backup(owner, "correct horse battery")



def test_restore_rolls_back_staged_files_when_provider_import_fails(tmp_path, monkeypatch):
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
    source_store.set_provider(owner, "gemini", {"api_key": "backup-secret"})
    archive = AccountBackupManager(
        source_root, provider_store=source_store
    ).create_backup(owner, "correct horse battery")

    target_root = tmp_path / "target"
    target_store = provider_store(target_root, tmp_path / "target-keyring")

    def fail_import(*args, **kwargs):
        raise ValueError("injected provider import failure")

    monkeypatch.setattr(target_store, "import_backup_config", fail_import)
    target = AccountBackupManager(target_root, provider_store=target_store)

    with pytest.raises(AccountBackupError, match="could not be safely restored"):
        target.restore_backup(owner, "correct horse battery", archive)

    assert not target.account_path(owner).exists()
    assert not list(target.users_root.glob(".elara-restore-*"))


def test_restore_never_replaces_destination_created_during_publication(tmp_path, monkeypatch):
    import elara.security.account_backup as backup_module
    source = AccountBackupManager(tmp_path / "source")
    source_dir = source.account_path("alice@example.com")
    source_dir.mkdir(parents=True)
    (source_dir / "backup.txt").write_text("from archive", encoding="utf-8")
    archive = source.create_backup("alice@example.com", "correct horse battery")
    target = AccountBackupManager(tmp_path / "target")
    destination = target.account_path("alice@example.com")
    original_publish = backup_module._publish_stage_no_replace
    def create_competing_destination(stage, dest):
        dest.mkdir()
        (dest / "concurrent.txt").write_text("must survive", encoding="utf-8")
        return original_publish(stage, dest)
    monkeypatch.setattr(backup_module, "_publish_stage_no_replace", create_competing_destination)
    with pytest.raises(AccountBackupError, match="will not overwrite"):
        target.restore_backup("alice@example.com", "correct horse battery", archive)
    assert (destination / "concurrent.txt").read_text(encoding="utf-8") == "must survive"
    assert not (destination / "backup.txt").exists()
    assert not list(target.users_root.glob(".elara-restore-*"))


def test_exclusive_publish_refuses_preexisting_empty_destination(tmp_path):
    import elara.security.account_backup as backup_module
    stage = tmp_path / "stage"
    destination = tmp_path / "destination"
    stage.mkdir()
    destination.mkdir()
    (stage / "payload.txt").write_text("staged", encoding="utf-8")
    with pytest.raises(FileExistsError):
        backup_module._publish_stage_no_replace(stage, destination)
    assert destination.is_dir()
    assert not (destination / "payload.txt").exists()
    assert (stage / "payload.txt").read_text(encoding="utf-8") == "staged"


def test_account_backup_includes_only_that_owners_browser_conversations(tmp_path):
    from elara.chat.repository import ConversationStore

    owner = "alice@example.com"
    source_root = tmp_path / "source"
    chat = ConversationStore(source_root / "conversations.db")
    alice_chat = chat.create(owner, "Alice private")
    chat.append_message(owner, alice_chat["id"], "user", "Alice secret transcript")
    chat.append_message(owner, alice_chat["id"], "assistant", "Alice reply")
    bob_chat = chat.create("bob@example.com", "Bob private")
    chat.append_message("bob@example.com", bob_chat["id"], "user", "Bob secret transcript")

    manager = AccountBackupManager(source_root)
    archive = manager.create_backup(owner, "correct horse battery")
    assert b"Alice secret transcript" not in archive
    assert b"Bob secret transcript" not in archive

    target_root = tmp_path / "target"
    restored_manager = AccountBackupManager(target_root)
    result = restored_manager.restore_backup(
        owner, "correct horse battery", archive
    )
    restored_chat = ConversationStore(target_root / "conversations.db")
    restored_list = restored_chat.list_for_owner(owner)
    assert len(restored_list) == 1
    assert restored_list[0]["id"] == alice_chat["id"]
    restored_messages = restored_chat.list_messages(owner, alice_chat["id"])
    assert [(message["role"], message["content"]) for message in restored_messages] == [
        ("user", "Alice secret transcript"),
        ("assistant", "Alice reply"),
    ]
    assert restored_chat.list_for_owner("bob@example.com") == []
    assert result["conversations_restored"] == 1
    assert result["messages_restored"] == 2


def test_chat_backup_restore_collision_does_not_publish_account_directory(tmp_path):
    from elara.chat.repository import ConversationStore

    owner = "alice@example.com"
    source_root = tmp_path / "source"
    source_chat = ConversationStore(source_root / "conversations.db")
    conversation = source_chat.create(owner, "Backup")
    archive = AccountBackupManager(source_root).create_backup(
        owner, "correct horse battery"
    )

    target_root = tmp_path / "target"
    target_chat = ConversationStore(target_root / "conversations.db")
    target_chat.create("bob@example.com", "Other user")
    target_chat.create(owner, "Already exists")

    # Reuse the archived ID to force a collision without modifying another owner's row.
    with target_chat._connect() as conn:
        conn.execute(
            "UPDATE conversations SET id = ? WHERE owner_id = ?",
            (conversation["id"], owner),
        )
        conn.commit()

    target = AccountBackupManager(target_root)
    with pytest.raises(AccountBackupError, match="Chat conversations could not be safely restored"):
        target.restore_backup(owner, "correct horse battery", archive)

    assert not target.account_path(owner).exists()
    assert len(target_chat.list_for_owner(owner)) == 1
    assert len(target_chat.list_for_owner("bob@example.com")) == 1


def test_inventory_includes_owner_scoped_chat_counts_without_account_files(tmp_path):
    from elara.chat.repository import ConversationStore

    owner = "alice@example.com"
    chat = ConversationStore(tmp_path / "conversations.db")
    first = chat.create(owner, "Private title")
    first_user = chat.append_message(owner, first["id"], "user", "hello 🌾")
    first_assistant = chat.append_message(owner, first["id"], "assistant", "reply")
    first = chat.get(owner, first["id"])
    second = chat.create(owner, "Empty conversation")
    other = chat.create("bob@example.com", "Bob private")
    chat.append_message("bob@example.com", other["id"], "user", "not Alice data")

    inventory = AccountBackupManager(tmp_path).inventory(owner)
    expected_chat_bytes = sum(len(value.encode("utf-8")) for value in (
        first["id"], "Private title", first["created_at"], first["updated_at"],
        second["id"], "Empty conversation", second["created_at"], second["updated_at"],
        "user", "hello 🌾", first_user["created_at"],
        "assistant", "reply", first_assistant["created_at"],
    ))
    assert inventory["files"] == 0
    assert inventory["conversations"] == 2
    assert inventory["messages"] == 2
    assert inventory["chat_bytes"] == expected_chat_bytes
    assert "not Alice data" not in str(inventory)