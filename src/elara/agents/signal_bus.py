from collections.abc import Callable

from elara.agents.events import AgentEvent


class AgentSignalBus:
    def __init__(self) -> None:
        self._subscribers: list[tuple[Callable[[AgentEvent], None], str]] = []
        # Each subscriber is (callback, agent_name_filter) where filter is None (all) or agent name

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

    def publish(self, event: AgentEvent) -> None:
        for subscriber, agent_name_filter in self._subscribers:
            # Deliver if no filter, or if filter matches the event's agent name
            if agent_name_filter is None or event.agent_name == agent_name_filter:
                subscriber(event)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def get_subscribed_agents(self) -> set[str]:
        """Return the set of agent names that have subscribers.

        """
        return {name for _, name in self._subscribers if name is not None}
