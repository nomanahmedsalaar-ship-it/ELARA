"""Tests for isolated per-account WhatsApp worker provisioning."""

from pathlib import Path

import pytest

from elara.channels.whatsapp.config import WhatsAppSettings
from elara.channels.whatsapp.worker import WhatsAppWorkerManager


def _settings(tmp_path: Path) -> WhatsAppSettings:
    return WhatsAppSettings(
        enabled=True,
        worker_host="127.0.0.1",
        worker_port=18081,
        access_token="x" * 48,
        verify_token="y" * 48,
        session_db=tmp_path / "whatsapp" / "session.db",
        media_dir=tmp_path / "whatsapp" / "media",
    )


def test_each_account_gets_separate_worker_storage_token_and_port(tmp_path):
    manager = WhatsAppWorkerManager(_settings(tmp_path))

    worker_a = manager.get_or_create("account-a")
    worker_b = manager.get_or_create("account-b")

    config_a = worker_a.worker.config
    config_b = worker_b.worker.config

    assert config_a.session_db != config_b.session_db
    assert config_a.media_dir != config_b.media_dir
    assert config_a.session_db.parent.parent == config_b.session_db.parent.parent
    assert config_a.access_token != config_b.access_token
    assert config_a.verify_token != config_b.verify_token
    assert len(config_a.verify_token) >= 32
    assert len(config_b.verify_token) >= 32
    assert config_a.port != config_b.port
    assert config_a.session_db.parent.name != "account-a"
    assert len(config_a.session_db.parent.name) == 64
    assert manager.account_count() == 2


def test_same_account_reuses_its_worker_and_credentials(tmp_path):
    manager = WhatsAppWorkerManager(_settings(tmp_path))

    first = manager.get_or_create("account-a")
    second = manager.get_or_create("account-a")

    assert first is second
    assert first.worker.config.access_token == second.worker.config.access_token
    assert first.worker.config.verify_token == second.worker.config.verify_token
    assert manager.account_count() == 1


@pytest.mark.parametrize("owner_id", ["", "   ", None])
def test_missing_account_identity_is_rejected(tmp_path, owner_id):
    manager = WhatsAppWorkerManager(_settings(tmp_path))

    with pytest.raises(ValueError, match="owner_id"):
        manager.get_or_create(owner_id)


def test_status_does_not_create_or_expose_another_accounts_worker(tmp_path):
    manager = WhatsAppWorkerManager(_settings(tmp_path))
    manager.get_or_create("account-a")

    assert manager.status_for_user("account-b") == {
        "running": False,
        "worker": {"running": False},
    }
    assert manager.account_count() == 1
