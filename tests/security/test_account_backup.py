from pathlib import Path

import pytest

from elara.security.account_backup import (
    AccountBackupError,
    AccountBackupManager,
    account_directory_key,
)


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
    }
    assert "not returned" not in str(inventory)


def test_backup_requires_strong_passphrase(tmp_path):
    manager = AccountBackupManager(tmp_path)
    with pytest.raises(AccountBackupError, match="at least 12"):
        manager.create_backup("alice@example.com", "short")
