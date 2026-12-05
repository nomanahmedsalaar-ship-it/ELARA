from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
import hashlib

from elara.channels.whatsapp.account_runtime import (
    WhatsAppAccountOptInStore,
    WhatsAppAccountService,
)
from elara.channels.whatsapp.config import WhatsAppSettings


@dataclass
class _WorkerConfig:
    host: str
    port: int
    verify_token: str
    access_token: str
    session_db: Path
    media_dir: Path


class _Supervisor:
    def __init__(self, config):
        self.worker = SimpleNamespace(config=config)


class _WorkerManager:
    def __init__(self, root):
        self.root = Path(root)
        self.workers = {}
        self.started = set()
        self.stopped = set()

    def get_or_create(self, owner_id):
        if owner_id not in self.workers:
            account = self.root / "users" / hashlib.sha256(owner_id.encode()).hexdigest()
            config = _WorkerConfig(
                host="127.0.0.1",
                port=19000 + len(self.workers),
                verify_token=f"verify-{owner_id}-{len(self.workers)}",
                access_token=f"access-{owner_id}-{len(self.workers)}",
                session_db=account / "session.db",
                media_dir=account / "media",
            )
            self.workers[owner_id] = _Supervisor(config)
        return self.workers[owner_id]

    async def start_for_user(self, owner_id):
        self.get_or_create(owner_id)
        self.started.add(owner_id)
        return True

    async def stop_for_user(self, owner_id):
        self.stopped.add(owner_id)
        self.workers.pop(owner_id, None)
        self.started.discard(owner_id)
        return True

    async def stop_all(self):
        self.workers.clear()
        self.started.clear()


class _Core:
    def __init__(self):
        self.approval_manager = object()


def _service(tmp_path, store, manager):
    return WhatsAppAccountService(
        WhatsAppSettings(session_db=tmp_path / "base" / "session.db",
                         media_dir=tmp_path / "base" / "media"),
        lambda _owner: _Core(),
        worker_manager=manager,
        opt_in_store=store,
    )


def test_whatsapp_opt_in_store_persists_and_disables_accounts(tmp_path):
    store = WhatsAppAccountOptInStore(tmp_path)

    store.enable("Member@Example.com")
    assert store.list_enabled() == ["member@example.com"]

    # A new store instance models a process restart.
    restarted = WhatsAppAccountOptInStore(tmp_path)
    assert restarted.list_enabled() == ["member@example.com"]
    restarted.disable("MEMBER@example.com")
    assert WhatsAppAccountOptInStore(tmp_path).list_enabled() == []


@pytest.mark.asyncio
async def test_app_shutdown_keeps_opt_in_and_new_service_restores_worker(tmp_path):
    store = WhatsAppAccountOptInStore(tmp_path)
    first_manager = _WorkerManager(tmp_path / "worker-data")
    first = _service(tmp_path, store, first_manager)

    assert await first.start_for_user("member@example.com") is True
    first_runtime = first.runtime_for_user("member@example.com")
    old_verify_token = first_runtime.settings.verify_token
    old_session_db = first_runtime.settings.session_db

    await first.stop_all()
    assert store.list_enabled() == ["member@example.com"]

    # The next process gets fresh worker credentials but the same session DB.
    second_manager = _WorkerManager(tmp_path / "worker-data")
    second = _service(tmp_path, WhatsAppAccountOptInStore(tmp_path), second_manager)
    result = await second.restore_opted_in_accounts()

    assert result == {"restored": 1, "failed": 0}
    restored = second.runtime_for_user("member@example.com")
    assert restored is not None
    assert restored.settings.session_db == old_session_db
    assert restored.settings.verify_token != old_verify_token
    assert second_manager.started == {"member@example.com"}


@pytest.mark.asyncio
async def test_user_stop_removes_auto_start_opt_in(tmp_path):
    store = WhatsAppAccountOptInStore(tmp_path)
    manager = _WorkerManager(tmp_path)
    service = _service(tmp_path, store, manager)

    await service.start_for_user("member@example.com")
    assert store.list_enabled() == ["member@example.com"]

    await service.stop_for_user("member@example.com")
    assert store.list_enabled() == []
    assert await service.restore_opted_in_accounts() == {"restored": 0, "failed": 0}


@pytest.mark.asyncio
async def test_supervisor_restarts_worker_after_whatsapp_disconnect_grace(tmp_path, monkeypatch):
    import asyncio
    from elara.channels.whatsapp.worker import WorkerSupervisor

    settings = WhatsAppSettings(
        enabled=True,
        worker_port=19080,
        access_token="test-access-token",
        verify_token="test-verify-token",
        session_db=tmp_path / "session.db",
        media_dir=tmp_path / "media",
        health_check_interval_seconds=0,
    )
    supervisor = WorkerSupervisor(settings)
    supervisor._running = True
    supervisor._health_check_interval = 0
    restarts = []

    async def health_check():
        return {
            "healthy": True,
            "worker_info": {"connection_state": "disconnected", "connected": False},
        }

    def restart():
        restarts.append(True)
        supervisor._running = False
        return True

    monkeypatch.setattr(supervisor.worker, "health_check", health_check)
    monkeypatch.setattr(supervisor.worker, "should_restart", lambda: True)
    monkeypatch.setattr(supervisor.worker, "stop", lambda: True)
    monkeypatch.setattr(supervisor.worker, "start", restart)

    async def no_wait(_seconds):
        supervisor._running = False

    monkeypatch.setattr(asyncio, "sleep", no_wait)

    await supervisor._monitor_loop()

    assert restarts == [True]
    assert supervisor.status["health"]["reason"] == "whatsapp_disconnected"


def test_opt_in_database_has_private_permissions_on_posix(tmp_path):
    import os

    store = WhatsAppAccountOptInStore(tmp_path)
    store.enable("member@example.com")
    if os.name == "posix":
        assert tmp_path.stat().st_mode & 0o777 == 0o700
        assert store.path.stat().st_mode & 0o777 == 0o600


@pytest.mark.asyncio
async def test_deleted_account_opt_in_is_removed_without_starting_worker(tmp_path):
    store = WhatsAppAccountOptInStore(tmp_path)
    store.enable("deleted@example.com")
    manager = _WorkerManager(tmp_path / "worker-data")
    service = _service(tmp_path, store, manager)

    result = await service.restore_opted_in_accounts(
        owner_validator=lambda _owner: False,
    )

    assert result == {"restored": 0, "failed": 0}
    assert store.list_enabled() == []
    assert manager.started == set()
