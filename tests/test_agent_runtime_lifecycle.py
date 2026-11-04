from elara.agents.agent import Agent
from elara.agents.runtime import AgentRuntime
from elara.agents.signal_bus import AgentSignalBus
from elara.agents.status import AgentStatus


def make_agent():
    return Agent(
        name="monitor_cell",
        role="System monitoring specialist",
        capabilities=("monitor", "health"),
    )


def test_runtime_starts_in_created_state():
    runtime = AgentRuntime(make_agent())
    assert runtime.status == AgentStatus.CREATED


def test_runtime_start_emits_started_event():
    bus = AgentSignalBus()
    events = []
    bus.subscribe(events.append)

    runtime = AgentRuntime(make_agent(), signal_bus=bus)
    runtime.start()

    assert runtime.status == AgentStatus.RUNNING
    assert events[-1].event_type == "agent.started"
    assert events[-1].agent_name == "monitor_cell"


def test_runtime_heartbeat_emits_event():
    bus = AgentSignalBus()
    events = []
    bus.subscribe(events.append)

    runtime = AgentRuntime(make_agent(), signal_bus=bus)
    runtime.start()
    runtime.heartbeat("Monitor healthy")

    assert runtime.status == AgentStatus.RUNNING
    assert events[-1].event_type == "agent.heartbeat"
    assert events[-1].message == "Monitor healthy"


def test_runtime_complete_emits_event():
    bus = AgentSignalBus()
    events = []
    bus.subscribe(events.append)

    runtime = AgentRuntime(make_agent(), signal_bus=bus)
    runtime.start()
    runtime.complete("Task completed")

    assert runtime.status == AgentStatus.COMPLETED
    assert events[-1].event_type == "agent.completed"


def test_runtime_failure_emits_red_event():
    bus = AgentSignalBus()
    events = []
    bus.subscribe(events.append)

    runtime = AgentRuntime(make_agent(), signal_bus=bus)
    runtime.start()
    runtime.fail("Ollama unavailable")

    assert runtime.status == AgentStatus.FAILED
    assert events[-1].event_type == "agent.failed"
    assert events[-1].severity == "red"
    assert events[-1].message == "Ollama unavailable"


def test_runtime_rejects_heartbeat_before_start():
    runtime = AgentRuntime(make_agent())

    try:
        runtime.heartbeat()
    except RuntimeError as exc:
        assert str(exc) == "Agent must be running"
    else:
        raise AssertionError("Expected RuntimeError")

def test_runtime_start_is_idempotent_when_already_running():
    bus = AgentSignalBus()
    events = []
    bus.subscribe(events.append)

    runtime = AgentRuntime(make_agent(), signal_bus=bus)
    runtime.start()
    runtime.start()

    assert runtime.status == AgentStatus.RUNNING
    assert [event.event_type for event in events] == ["agent.started"]

def test_runtime_rejects_complete_before_start():
    runtime = AgentRuntime(make_agent())

    try:
        runtime.complete()
    except RuntimeError as exc:
        assert str(exc) == "Agent must be running"
    else:
        raise AssertionError("Expected RuntimeError")

def test_runtime_rejects_failure_before_start():
    runtime = AgentRuntime(make_agent())

    try:
        runtime.fail("Test failure")
    except RuntimeError as exc:
        assert str(exc) == "Agent must be running"
    else:
        raise AssertionError("Expected RuntimeError")

def test_runtime_rejects_restart_after_failure():
    runtime = AgentRuntime(make_agent())

    runtime.start()
    runtime.fail("Test failure")

    try:
        runtime.start()
    except RuntimeError as exc:
        assert str(exc) == "Cannot start agent from state: failed"
    else:
        raise AssertionError("Expected RuntimeError")

def test_runtime_can_restart_after_completion():
    bus = AgentSignalBus()
    events = []
    bus.subscribe(events.append)

    runtime = AgentRuntime(make_agent(), signal_bus=bus)
    runtime.start()
    runtime.complete("First task completed")
    runtime.start()

    assert runtime.status == AgentStatus.RUNNING
    assert [event.event_type for event in events] == [
        "agent.started",
        "agent.completed",
        "agent.started",
    ]

def test_runtime_rejects_heartbeat_after_failure():
    runtime = AgentRuntime(make_agent())

    runtime.start()
    runtime.fail("Test failure")

    try:
        runtime.heartbeat()
    except RuntimeError as exc:
        assert str(exc) == "Agent must be running"
    else:
        raise AssertionError("Expected RuntimeError")
