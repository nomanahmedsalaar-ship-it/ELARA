from elara.agents.status import AgentStatus
from elara.agents.events import AgentEvent
from elara.agents.signal_bus import AgentSignalBus


def test_agent_status_values():
    assert AgentStatus.CREATED.value == "created"
    assert AgentStatus.IDLE.value == "idle"
    assert AgentStatus.RUNNING.value == "running"
    assert AgentStatus.COMPLETED.value == "completed"
    assert AgentStatus.FAILED.value == "failed"
    assert AgentStatus.BLOCKED.value == "blocked"


def test_agent_event_contains_core_information():
    event = AgentEvent(
        event_type="agent.started",
        agent_name="monitor_cell",
        message="Monitor started",
    )

    assert event.event_type == "agent.started"
    assert event.agent_name == "monitor_cell"
    assert event.message == "Monitor started"


def test_signal_bus_delivers_events():
    bus = AgentSignalBus()
    received = []

    bus.subscribe(received.append)

    event = AgentEvent(
        event_type="agent.failed",
        agent_name="monitor_cell",
        message="Test failure",
    )

    bus.publish(event)

    assert received == [event]


def test_signal_bus_can_report_failure():
    bus = AgentSignalBus()
    received = []

    bus.subscribe(received.append)

    bus.publish(
        AgentEvent(
            event_type="agent.failed",
            agent_name="monitor_cell",
            message="Ollama unavailable",
            severity="red",
        )
    )

    assert len(received) == 1
    assert received[0].severity == "red"
