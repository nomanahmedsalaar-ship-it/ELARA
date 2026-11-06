"""Tests for the typed domain event system (Phase 2)."""

import pytest

from elara.events import (
    DomainEvent,
    EventBus,
    TaskCreated,
    TaskCompleted,
    StepStarted,
    StepCompleted,
    ApprovalRequested,
    ExecutionError,
    get_event_bus,
    set_event_bus,
)


# ---------------------------------------------------------------------------
# DomainEvent
# ---------------------------------------------------------------------------

def test_domain_event_defaults():
    event = DomainEvent(
        event_type="test.type",
        source="test",
        message="hello",
    )
    assert event.event_type == "test.type"
    assert event.source == "test"
    assert event.message == "hello"
    assert event.severity == "info"
    assert event.timestamp is not None
    assert event.metadata == {}


def test_domain_event_is_immutable():
    event = DomainEvent(
        event_type="test.type",
        source="test",
        message="hello",
    )
    with pytest.raises(Exception):
        event.message = "changed"  # type: ignore[misc]


def test_domain_event_rejects_empty_event_type():
    with pytest.raises(ValueError, match="event_type"):
        DomainEvent(event_type="   ", source="test", message="hello")


def test_domain_event_rejects_empty_source():
    with pytest.raises(ValueError, match="source"):
        DomainEvent(event_type="test.type", source="", message="hello")


def test_domain_event_rejects_empty_message():
    with pytest.raises(ValueError, match="message"):
        DomainEvent(event_type="test.type", source="test", message="")


def test_task_event_subclasses():
    event = TaskCreated(
        source="test",
        message="task created",
        task_id="t-1",
        goal="do something",
    )
    assert event.event_type == "task.created"
    assert isinstance(event, DomainEvent)
    assert event.task_id == "t-1"
    assert event.goal == "do something"


def test_task_completed_event():
    event = TaskCompleted(
        source="test",
        message="done",
        task_id="t-1",
        result="42",
    )
    assert event.event_type == "task.completed"
    assert event.result == "42"


# ---------------------------------------------------------------------------
# EventBus
# ---------------------------------------------------------------------------

def test_event_bus_publishes_to_type_handlers():
    bus = EventBus()
    seen = []

    def handler(event):
        seen.append(event)

    bus.subscribe(handler, event_type="task.created")
    bus.publish(
        TaskCreated(source="s", message="m", task_id="t-1")
    )
    assert len(seen) == 1
    assert seen[0].task_id == "t-1"


def test_event_bus_wildcard_handler_receives_all():
    bus = EventBus()
    seen = []

    def handler(event):
        seen.append(event)

    bus.subscribe(handler)
    bus.publish(TaskCreated(source="s", message="m", task_id="t-1"))
    bus.publish(
        DomainEvent(event_type="other.type", source="s", message="x")
    )
    assert len(seen) == 2


def test_event_bus_source_filtering():
    bus = EventBus()
    seen = []

    def handler(event):
        seen.append(event)

    bus.subscribe(handler, source="alpha")
    bus.publish(
        DomainEvent(event_type="x", source="alpha", message="m1")
    )
    bus.publish(
        DomainEvent(event_type="x", source="beta", message="m2")
    )
    assert len(seen) == 1
    assert seen[0].source == "alpha"


def test_event_bus_unsubscribe():
    bus = EventBus()
    seen = []

    def handler(event):
        seen.append(event)

    bus.subscribe(handler, event_type="task.created")
    bus.unsubscribe(handler, event_type="task.created")
    bus.publish(TaskCreated(source="s", message="m", task_id="t-1"))
    assert seen == []


def test_event_bus_on_decorator():
    bus = EventBus()
    seen = []

    @bus.on("task.completed")
    def handler(event):
        seen.append(event)

    bus.publish(
        TaskCompleted(source="s", message="done", task_id="t-1", result="ok")
    )
    assert len(seen) == 1


def test_event_bus_handler_failure_is_isolated(capsys):
    bus = EventBus()
    results = []

    def failing(event):
        raise RuntimeError("boom")

    def ok(event):
        results.append(event)

    bus.subscribe(failing, event_type="task.created")
    bus.subscribe(ok, event_type="task.created")

    # The failing handler must not prevent the other from running.
    bus.publish(TaskCreated(source="s", message="m", task_id="t-1"))
    assert len(results) == 1


def test_event_bus_duplicate_subscribe_is_idempotent():
    bus = EventBus()
    seen = []

    def handler(event):
        seen.append(event)

    bus.subscribe(handler, event_type="task.created")
    bus.subscribe(handler, event_type="task.created")
    bus.publish(TaskCreated(source="s", message="m", task_id="t-1"))
    assert len(seen) == 1


def test_event_bus_handler_count_and_clear():
    bus = EventBus()

    def h1(event):
        pass

    def h2(event):
        pass

    bus.subscribe(h1, event_type="a")
    bus.subscribe(h2)
    assert bus.handler_count == 2
    bus.clear()
    assert bus.handler_count == 0


def test_event_bus_handlers_for():
    bus = EventBus()

    def h1(event):
        pass

    bus.subscribe(h1, event_type="task.created")
    assert bus.handlers_for("task.created") == [h1]
    assert bus.handlers_for("task.completed") == []


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

def test_get_event_bus_returns_singleton():
    bus = get_event_bus()
    assert bus is get_event_bus()


def test_set_event_bus_replaces_singleton():
    fresh = EventBus()
    set_event_bus(fresh)
    assert get_event_bus() is fresh
    set_event_bus(None)  # reset for other tests


# ---------------------------------------------------------------------------
# Approval / error event types
# ---------------------------------------------------------------------------

def test_approval_event_types():
    requested = ApprovalRequested(
        source="s", message="m", request_id="r-1", tool_name="terminal"
    )
    assert requested.event_type == "approval.requested"

    from elara.events import ApprovalGranted, ApprovalDenied

    granted = ApprovalGranted(
        source="s", message="m", request_id="r-1", tool_name="terminal"
    )
    assert granted.event_type == "approval.granted"

    denied = ApprovalDenied(
        source="s", message="m", request_id="r-1", tool_name="terminal"
    )
    assert denied.event_type == "approval.denied"


def test_execution_error_event():
    event = ExecutionError(
        source="s",
        message="tool failed",
        error="boom",
        retry_count=2,
        recovery_attempted=True,
    )
    assert event.event_type == "error.execution"
    assert event.retry_count == 2
    assert event.recovery_attempted is True
