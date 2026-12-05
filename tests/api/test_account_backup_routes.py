import os

from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api import account_backup_routes


def _client(tmp_path, monkeypatch, identity="alice@example.com"):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(
        account_backup_routes,
        "get_current_user",
        lambda request: {"sub": identity, "role": "reader"},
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
