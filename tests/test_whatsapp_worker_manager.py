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


def test_reprovisioned_account_reuses_session_and_media_but_rotates_worker_tokens(tmp_path):
    import asyncio

    manager = WhatsAppWorkerManager(_settings(tmp_path))
    first = manager.get_or_create("account-a")
    first_config = first.worker.config

    assert asyncio.run(manager.stop_for_user("account-a")) is True

    second = manager.get_or_create("account-a")
    second_config = second.worker.config

    # WhatsApp's Neonize device session and downloaded media survive worker
    # process/supervisor replacement; ephemeral worker credentials do not.
    assert second_config.session_db == first_config.session_db
    assert second_config.media_dir == first_config.media_dir
    assert second_config.access_token != first_config.access_token
    assert second_config.verify_token != first_config.verify_token
    assert 1024 <= second_config.port <= 65535
    assert manager.resolve_verify_token(first_config.verify_token) is None
    assert manager.resolve_verify_token(second_config.verify_token) is not None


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

def test_verify_token_resolves_only_its_own_opaque_account_key(tmp_path):
    manager = WhatsAppWorkerManager(_settings(tmp_path))
    worker_a = manager.get_or_create("account-a")
    worker_b = manager.get_or_create("account-b")

    resolved_a = manager.resolve_verify_token(worker_a.worker.config.verify_token)
    resolved_b = manager.resolve_verify_token(worker_b.worker.config.verify_token)

    assert resolved_a == (manager._owner_key("account-a"), worker_a)
    assert resolved_b == (manager._owner_key("account-b"), worker_b)
    assert resolved_a[0] != resolved_b[0]
    assert manager.resolve_verify_token("invalid-token") is None
    assert manager.resolve_verify_token("") is None


@pytest.mark.asyncio
async def test_stopping_account_revokes_its_verify_token(tmp_path):
    manager = WhatsAppWorkerManager(_settings(tmp_path))
    worker = manager.get_or_create("account-a")
    token = worker.worker.config.verify_token

    assert manager.resolve_verify_token(token) is not None
    assert await manager.stop_for_user("account-a") is True
    assert manager.resolve_verify_token(token) is None
    assert manager.account_count() == 0


@pytest.mark.asyncio
async def test_stop_all_revokes_all_verify_tokens(tmp_path):
    manager = WhatsAppWorkerManager(_settings(tmp_path))
    workers = [
        manager.get_or_create("account-a"),
        manager.get_or_create("account-b"),
    ]
    tokens = [worker.worker.config.verify_token for worker in workers]

    await manager.stop_all()

    assert all(manager.resolve_verify_token(token) is None for token in tokens)
    assert manager.account_count() == 0



@pytest.mark.asyncio
async def test_supervisor_reports_recovery_after_worker_becomes_healthy(tmp_path, monkeypatch):
    from elara.channels.whatsapp.worker import WorkerSupervisor

    supervisor = WorkerSupervisor(_settings(tmp_path))
    supervisor._running = True
    supervisor._health_check_interval = 0
    states = iter([
        {"healthy": False, "reason": "connection_refused"},
        {"healthy": True, "worker_info": {"status": "connected"}},
    ])
    notifications = []

    async def health_check():
        health = next(states)
        if health["healthy"]:
            supervisor._running = False
        return health

    monkeypatch.setattr(supervisor.worker, "health_check", health_check)
    monkeypatch.setattr(supervisor.worker, "should_restart", lambda: True)
    monkeypatch.setattr(supervisor.worker, "stop", lambda: True)
    monkeypatch.setattr(supervisor.worker, "start", lambda: True)
    async def no_wait(_seconds):
        return None
    monkeypatch.setattr("elara.channels.whatsapp.worker.asyncio.sleep", no_wait)
    supervisor.add_callback("on_health_change", notifications.append)

    await supervisor._monitor_loop()

    assert notifications == [{"healthy": False, "reason": "connection_refused"},
                             {"healthy": True, "worker_info": {"status": "connected"}}]


@pytest.mark.asyncio
async def test_supervisor_records_failed_worker_restart(tmp_path, monkeypatch):
    from elara.channels.whatsapp.worker import WorkerSupervisor

    supervisor = WorkerSupervisor(_settings(tmp_path))
    supervisor._running = True
    supervisor._health_check_interval = 0
    notifications = []

    async def health_check():
        return {"healthy": False, "reason": "process_dead"}

    monkeypatch.setattr(supervisor.worker, "health_check", health_check)
    monkeypatch.setattr(supervisor.worker, "should_restart", lambda: True)
    monkeypatch.setattr(supervisor.worker, "stop", lambda: True)
    monkeypatch.setattr(supervisor.worker, "start", lambda: False)
    async def no_wait(_seconds):
        supervisor._running = False
    monkeypatch.setattr("elara.channels.whatsapp.worker.asyncio.sleep", no_wait)
    supervisor.add_callback("on_health_change", notifications.append)

    await supervisor._monitor_loop()

    assert supervisor.status["health"] == {
        "healthy": False,
        "reason": "restart_failed",
        "pid": None,
    }
    assert notifications == [
        {"healthy": False, "reason": "process_dead"},
        {"healthy": False, "reason": "restart_failed", "pid": None},
    ]

@pytest.mark.parametrize(
    ("supplied", "expected", "matches"),
    [
        ("correct-token", "correct-token", True),
        ("wrong-token", "correct-token", False),
        ("correct-token-suffix", "correct-token", False),
        ("", "correct-token", False),
        ("correct-token", "", False),
        ("ٹیسٹ", "ٹیسٹ", True),
        ("ٹیسٹ", "test", False),
    ],
)
def test_worker_bearer_token_comparison_is_exact_and_unicode_safe(supplied, expected, matches):
    from elara.channels.whatsapp.worker import constant_time_token_matches

    assert constant_time_token_matches(supplied, expected) is matches



@pytest.mark.asyncio
async def test_supervisor_restarts_worker_after_terminal_whatsapp_disconnect(tmp_path, monkeypatch):
    from elara.channels.whatsapp.worker import WorkerSupervisor

    supervisor = WorkerSupervisor(_settings(tmp_path))
    supervisor._running = True
    supervisor._health_check_interval = 0
    health = {
        "healthy": True,
        "worker_info": {"status": "running", "connection_state": "disconnected"},
    }
    starts = []
    stops = []

    async def health_check():
        return health

    def start():
        starts.append(True)
        supervisor._running = False
        return True

    monkeypatch.setattr(supervisor.worker, "health_check", health_check)
    monkeypatch.setattr(supervisor.worker, "should_restart", lambda: True)
    monkeypatch.setattr(supervisor.worker, "stop", lambda: stops.append(True) or True)
    monkeypatch.setattr(supervisor.worker, "start", start)

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr("elara.channels.whatsapp.worker.asyncio.sleep", no_wait)
    await supervisor._monitor_loop()

    assert starts == [True]
    assert stops == [True]
    assert health["healthy"] is False
    assert health["reason"] == "whatsapp_disconnected"


@pytest.mark.asyncio
async def test_supervisor_does_not_restart_during_whatsapp_reconnect_grace(tmp_path, monkeypatch):
    from elara.channels.whatsapp.worker import WorkerSupervisor

    supervisor = WorkerSupervisor(_settings(tmp_path))
    supervisor._running = True
    supervisor._health_check_interval = 0
    starts = []
    stops = []

    async def health_check():
        supervisor._running = False
        return {
            "healthy": True,
            "worker_info": {"status": "running", "connection_state": "reconnecting"},
        }

    monkeypatch.setattr(supervisor.worker, "health_check", health_check)
    monkeypatch.setattr(supervisor.worker, "start", lambda: starts.append(True) or True)
    monkeypatch.setattr(supervisor.worker, "stop", lambda: stops.append(True) or True)

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr("elara.channels.whatsapp.worker.asyncio.sleep", no_wait)
    await supervisor._monitor_loop()

    assert starts == []
    assert stops == []
    assert supervisor._last_health["healthy"] is True
