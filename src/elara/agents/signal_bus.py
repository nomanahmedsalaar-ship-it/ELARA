from collections.abc import Callable

from elara.agents.events import AgentEvent


class AgentSignalBus:
    def __init__(self) -> None:
        self._subscribers: list[tuple[Callable[[AgentEvent], None], str]] = []

    def subscribe(
        self,
        subscriber: Callable[[AgentEvent], None],
        agent_name: str | None = None,
    ) -> None:
        """Subscribe to events.

        If agent_name is provided, only receive events from that agent.
        If None, receive all events.
        """
        self._subscribers.append((subscriber, agent_name))

    def unsubscribe(
        self,
        subscriber: Callable[[AgentEvent], None],
        agent_name: str | None = None,
    ) -> None:
        """Unsubscribe from events."""
        self._subscribers = [
            sub
            for sub in self._subscribers
            if not (sub[0] is subscriber and sub[1] == agent_name)
        ]

    def send_message(self, agent_name: str, message: str, event_type: str = "message", severity: str = "info") -> None:
        """Send a message to a specific agent via the signal bus."""
        if not agent_name or not agent_name.strip():
            raise ValueError("Agent name cannot be empty")
        if not message or not message.strip():
            raise ValueError("Message cannot be empty")
        event = AgentEvent(
            event_type=event_type,
            agent_name=agent_name.strip(),
            message=message.strip(),
            severity=severity,
        )
        self.publish(event)

    def publish(self, event: AgentEvent) -> None:
        for subscriber, agent_name_filter in self._subscribers:
            if agent_name_filter is None or event.agent_name == agent_name_filter:
                subscriber(event)

    def unsubscribe(
        self,
        subscriber: Callable[[AgentEvent], None],
        agent_name: str | None = None,
    ) -> None:
        self._subscribers = [
            sub
            for sub in self._subscribers
            if not (sub[0] is subscriber and sub[1] == agent_name)
        ]

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def get_subscribed_agents(self) -> set[str]:
        return {name for _, name in self._subscribers if name is not None}
