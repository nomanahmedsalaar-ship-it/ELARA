from elara.agents.events import AgentEvent
from elara.agents.receiver import MainSignalReceiver


def test_receiver_stores_events():
    receiver = MainSignalReceiver()

    event = AgentEvent(
        event_type="agent.heartbeat",
        agent_name="monitor_cell",
        message="Healthy",
    )

    receiver.receive(event)

    assert receiver.events == [event]
    assert receiver.has_failures is False


def test_receiver_detects_red_failure():
    receiver = MainSignalReceiver()

    event = AgentEvent(
        event_type="agent.failed",
        agent_name="monitor_cell",
        message="Server unavailable",
        severity="red",
    )

    receiver.receive(event)

    assert receiver.has_failures is True
    assert receiver.latest_failure == event


def test_receiver_keeps_multiple_failures():
    receiver = MainSignalReceiver()

    first = AgentEvent(
        event_type="agent.failed",
        agent_name="monitor_cell",
        message="Failure 1",
        severity="red",
    )
    second = AgentEvent(
        event_type="agent.failed",
        agent_name="health_cell",
        message="Failure 2",
        severity="red",
    )

    receiver.receive(first)
    receiver.receive(second)

    assert len(receiver.failures) == 2
    assert receiver.latest_failure == second
