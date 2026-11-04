from __future__ import annotations

import pathlib
import tempfile

import pytest

from elara.tasks.repository import TaskStore
from elara.tasks.triggers import (
    TriggerConfigError,
    TriggerEngine,
    TriggerRegistry,
)


@pytest.fixture
def store():
    fd, path = tempfile.mkstemp(suffix=".db")
    import os

    os.close(fd)
    pathlib.Path(path).unlink(missing_ok=True)

    db = TaskStore(db_path=path)

    yield db

    pathlib.Path(path).unlink(missing_ok=True)


@pytest.fixture
def registry(store):
    return TriggerRegistry(store)


def test_register_rejects_invalid_trigger_config(registry):
    with pytest.raises(TriggerConfigError):
        registry.register(
            "memory-invalid",
            "memory",
            {},
        )

    with pytest.raises(TriggerConfigError):
        registry.register(
            "health-invalid",
            "health",
            {"component": 123},
        )

    with pytest.raises(TriggerConfigError):
        registry.register(
            "file-invalid",
            "file",
            {"path": "C:/test.txt"},
        )

    with pytest.raises(TriggerConfigError):
        registry.register(
            "unknown",
            "unknown",
            {},
        )


@pytest.mark.parametrize(
    ("trigger_type", "config", "event_data"),
    [
        (
            "memory",
            {"pattern": "urgent"},
            {"content": "An URGENT memory event occurred"},
        ),
        (
            "health",
            {"component": "cpu"},
            {"component": "cpu", "status": "warning"},
        ),
        (
            "file",
            {"path": "C:/watched", "event_types": ["created", "modified"]},
            {"event_type": "created", "path": "C:/watched/test.txt"},
        ),
    ],
)
def test_matching_event_creates_task(
    registry,
    store,
    trigger_type,
    config,
    event_data,
):
    registry.register(
        f"trigger-{trigger_type}",
        trigger_type,
        config,
    )

    task = registry.dispatch_event(trigger_type, event_data)

    assert task is not None
    assert task.status.value == "pending"
    assert task.metadata["trigger_id"] == f"trigger-{trigger_type}"
    assert task.metadata["trigger_type"] == trigger_type
    assert task.metadata["event_data"] == event_data

    events = store.get_recent_events(
        f"trigger-{trigger_type}",
        window_seconds=60,
    )
    assert len(events) == 1
    assert events[0]["event_type"] == trigger_type


def test_non_matching_event_does_not_create_task(registry, store):
    registry.register(
        "memory-match",
        "memory",
        {"pattern": "urgent"},
    )

    task = registry.dispatch_event(
        "memory",
        {"content": "ordinary information"},
    )

    assert task is None
    assert store.get_pending_tasks() == []
    assert store.get_recent_events("memory-match", 60) == []


def test_disable_and_enable_trigger(registry):
    registry.register(
        "memory-toggle",
        "memory",
        {"pattern": "hello"},
    )

    assert registry.disable("memory-toggle")["enabled"] is False
    assert registry.dispatch_event(
        "memory",
        {"content": "hello"},
    ) is None

    assert registry.enable("memory-toggle")["enabled"] is True
    assert registry.dispatch_event(
        "memory",
        {"content": "hello"},
    ) is not None


def test_unregister_trigger_removes_persistent_trigger(registry, store):
    registry.register(
        "memory-remove",
        "memory",
        {"pattern": "remove"},
    )

    assert registry.unregister("memory-remove") is True
    assert store.get_trigger("memory-remove") is None
    assert registry.dispatch_event(
        "memory",
        {"content": "remove"},
    ) is None


def test_trigger_configuration_survives_registry_reload(store):
    first = TriggerRegistry(store)
    first.register(
        "persistent-memory",
        "memory",
        {"pattern": "persistent"},
        cooldown_seconds=10,
        max_per_window=3,
        window_seconds=60,
    )

    second = TriggerRegistry(store)

    triggers = second.list()
    assert len(triggers) == 1
    assert triggers[0]["id"] == "persistent-memory"
    assert triggers[0]["trigger_type"] == "memory"
    assert triggers[0]["config"] == {"pattern": "persistent"}
    assert triggers[0]["cooldown_seconds"] == 10
    assert triggers[0]["max_per_window"] == 3
    assert triggers[0]["window_seconds"] == 60


def test_cooldown_suppresses_immediate_duplicate(registry, store):
    registry.register(
        "cooldown-memory",
        "memory",
        {"pattern": "repeat"},
        cooldown_seconds=60,
    )

    first = registry.dispatch_event(
        "memory",
        {"content": "repeat"},
    )
    second = registry.dispatch_event(
        "memory",
        {"content": "repeat"},
    )

    assert first is not None
    assert second is None
    assert len(store.get_pending_tasks()) == 1


def test_rate_limit_suppresses_events_after_limit(registry, store):
    registry.register(
        "rate-memory",
        "memory",
        {"pattern": "rate"},
        max_per_window=1,
        window_seconds=60,
    )

    first = registry.dispatch_event(
        "memory",
        {"content": "rate"},
    )
    second = registry.dispatch_event(
        "memory",
        {"content": "rate"},
    )

    assert first is not None
    assert second is None
    assert len(store.get_pending_tasks()) == 1


def test_loop_protection_suppresses_duplicate_pending_trigger_task(
    registry,
    store,
):
    registry.register(
        "loop-memory",
        "memory",
        {"pattern": "loop"},
    )

    first = registry.dispatch_event(
        "memory",
        {"content": "loop"},
    )
    second = registry.dispatch_event(
        "memory",
        {"content": "loop"},
    )

    assert first is not None
    assert second is None
    assert len(store.get_pending_tasks()) == 1


def test_trigger_engine_dispatches_through_registry(registry):
    engine = TriggerEngine(
        registry,
        poll_interval_seconds=0.01,
    )

    registry.register(
        "engine-memory",
        "memory",
        {"pattern": "engine"},
    )

    task = engine.dispatch(
        "memory",
        {"content": "engine event"},
    )

    assert task is not None
    assert task.metadata["trigger_id"] == "engine-memory"
