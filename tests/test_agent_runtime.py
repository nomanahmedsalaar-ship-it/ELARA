import pytest
from elara.agents.events import AgentEvent
from elara.agents.signal_bus import AgentSignalBus
from elara.agents.status import AgentStatus


def test_agent_status_values() -> None:
    assert AgentStatus.CREATED.value == "created"
    assert AgentStatus.IDLE.value == "idle"
    assert AgentStatus.RUNNING.value == "running"
    assert AgentStatus.COMPLETED.value == "completed"
    assert AgentStatus.FAILED.value == "failed"
    assert AgentStatus.BLOCKED.value == "blocked"


def test_agent_event_contains_core_information() -> None:
    event = AgentEvent(
        event_type="agent.started",
        agent_name="TestAgent",
        message="Agent started successfully",
        severity="info",
    )
    assert event.event_type == "agent.started"
    assert event.agent_name == "TestAgent"
    assert event.message == "Agent started successfully"
    assert event.severity == "info"
    assert event.timestamp is not None


def test_signal_bus_delivers_events() -> None:
    bus = AgentSignalBus()
    received: list[AgentEvent] = []

    def handler(event: AgentEvent) -> None:
        received.append(event)

    bus.subscribe(handler)
    event = AgentEvent(
        event_type="test",
        agent_name="AgentA",
        message="Hello",
        severity="info",
    )
    bus.publish(event)

    assert len(received) == 1
    assert received[0].event_type == "test"
    assert received[0].agent_name == "AgentA"
    assert received[0].message == "Hello"
    assert received[0].severity == "info"


def test_signal_bus_can_report_failure() -> None:
    bus = AgentSignalBus()
    failures: list[AgentEvent] = []

    def handler(event: AgentEvent) -> None:
        if event.severity == "red":
            failures.append(event)

    bus.subscribe(handler)
    bus.publish(
        AgentEvent(
            event_type="agent.failed",
            agent_name="AgentA",
            message="Something went wrong",
            severity="red",
        )
    )

    assert len(failures) == 1
    assert failures[0].severity == "red"
    assert failures[0].event_type == "agent.failed"


def test_signal_bus_subscribe_filter_by_agent_name() -> None:
    bus = AgentSignalBus()
    events_from_a: list[AgentEvent] = []
    events_from_b: list[AgentEvent] = []

    def handler_a(event: AgentEvent) -> None:
        events_from_a.append(event)

    def handler_b(event: AgentEvent) -> None:
        events_from_b.append(event)

    bus.subscribe(handler_a, agent_name="AgentA")
    bus.subscribe(handler_b, agent_name="AgentB")

    bus.publish(AgentEvent(event_type="msg", agent_name="AgentA", message="from A"))
    bus.publish(AgentEvent(event_type="msg", agent_name="AgentB", message="from B"))
    bus.publish(AgentEvent(event_type="msg", agent_name="AgentC", message="from C"))

    assert len(events_from_a) == 1
    assert events_from_a[0].agent_name == "AgentA"
    assert len(events_from_b) == 1
    assert events_from_b[0].agent_name == "AgentB"


def test_signal_bus_subscribe_no_filter_receives_all() -> None:
    bus = AgentSignalBus()
    all_events: list[AgentEvent] = []

    def handler_all(event: AgentEvent) -> None:
        all_events.append(event)

    bus.subscribe(handler_all)
    bus.publish(AgentEvent(event_type="msg", agent_name="AgentA", message="from A"))
    bus.publish(AgentEvent(event_type="msg", agent_name="AgentB", message="from B"))

    assert len(all_events) == 2


def test_signal_bus_send_message_basic() -> None:
    bus = AgentSignalBus()
    received: list[AgentEvent] = []

    def handler(event: AgentEvent) -> None:
        received.append(event)

    bus.subscribe(handler)
    bus.send_message("AgentX", "Hello World")

    assert len(received) == 1
    assert received[0].agent_name == "AgentX"
    assert received[0].message == "Hello World"
    assert received[0].event_type == "message"
    assert received[0].severity == "info"


def test_signal_bus_send_message_validation_empty_agent_name() -> None:
    bus = AgentSignalBus()
    with pytest.raises(ValueError, match="Agent name cannot be empty"):
        bus.send_message("", "test")


def test_signal_bus_send_message_validation_whitespace_agent_name() -> None:
    bus = AgentSignalBus()
    with pytest.raises(ValueError, match="Agent name cannot be empty"):
        bus.send_message("   ", "test")


def test_signal_bus_send_message_validation_empty_message() -> None:
    bus = AgentSignalBus()
    with pytest.raises(ValueError, match="Message cannot be empty"):
        bus.send_message("AgentX", "")


def test_signal_bus_send_message_validation_whitespace_message() -> None:
    bus = AgentSignalBus()
    with pytest.raises(ValueError, match="Message cannot be empty"):
        bus.send_message("AgentX", "   ")


def test_signal_bus_send_message_custom_event_type_and_severity() -> None:
    bus = AgentSignalBus()
    received: list[AgentEvent] = []

    def handler(event: AgentEvent) -> None:
        received.append(event)

    bus.subscribe(handler)
    bus.send_message("AgentY", "Custom alert", event_type="alert", severity="warning")

    assert len(received) == 1
    assert received[0].event_type == "alert"
    assert received[0].severity == "warning"
    assert received[0].message == "Custom alert"


def test_signal_bus_send_message_targeted_delivery() -> None:
    bus = AgentSignalBus()
    events_a: list[AgentEvent] = []
    events_b: list[AgentEvent] = []

    def handler_a(event: AgentEvent) -> None:
        events_a.append(event)

    def handler_b(event: AgentEvent) -> None:
        events_b.append(event)

    bus.subscribe(handler_a, agent_name="AgentA")
    bus.subscribe(handler_b, agent_name="AgentB")

    bus.send_message("AgentA", "Hello A")
    bus.send_message("AgentB", "Hello B")
    bus.send_message("AgentC", "Hello C")

    assert len(events_a) == 1
    assert events_a[0].message == "Hello A"
    assert len(events_b) == 1
    assert events_b[0].message == "Hello B"


def test_signal_bus_send_message_no_filter_receives_all() -> None:
    bus = AgentSignalBus()
    all_events: list[AgentEvent] = []

    def handler_all(event: AgentEvent) -> None:
        all_events.append(event)

    bus.subscribe(handler_all)
    bus.send_message("AgentA", "Hello A")
    bus.send_message("AgentB", "Hello B")

    assert len(all_events) == 2
    assert all_events[0].agent_name == "AgentA"
    assert all_events[1].agent_name == "AgentB"


def test_signal_bus_unsubscribe() -> None:
    bus = AgentSignalBus()
    handler = lambda e: None
    bus.subscribe(handler)
    assert bus.subscriber_count == 1
    bus.unsubscribe(handler)
    assert bus.subscriber_count == 0


def test_signal_bus_unsubscribe_with_agent_name() -> None:
    bus = AgentSignalBus()
    handler = lambda e: None
    bus.subscribe(handler, agent_name="AgentA")
    assert bus.subscriber_count == 1
    bus.unsubscribe(handler, agent_name="AgentA")
    assert bus.subscriber_count == 0


def test_signal_bus_get_subscribed_agents() -> None:
    bus = AgentSignalBus()
    bus.subscribe(lambda e: None, agent_name="AgentX")
    bus.subscribe(lambda e: None, agent_name="AgentY")
    bus.subscribe(lambda e: None)

    agents = bus.get_subscribed_agents()
    assert "AgentX" in agents
    assert "AgentY" in agents
    assert len(agents) == 2


def test_signal_bus_subscriber_count() -> None:
    bus = AgentSignalBus()
    assert bus.subscriber_count == 0
    bus.subscribe(lambda e: None)
    assert bus.subscriber_count == 1
    bus.subscribe(lambda e: None, agent_name="AgentA")
    assert bus.subscriber_count == 2
