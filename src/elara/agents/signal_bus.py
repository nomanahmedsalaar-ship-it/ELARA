from collections.abc import Callable

from elara.agents.events import AgentEvent


class AgentSignalBus:
    def __init__(self) -> None:
        self._subscribers: list[Callable[[AgentEvent], None]] = []

    def subscribe(
        self,
        subscriber: Callable[[AgentEvent], None],
    ) -> None:
        if subscriber not in self._subscribers:
            self._subscribers.append(subscriber)

    def unsubscribe(
        self,
        subscriber: Callable[[AgentEvent], None],
    ) -> None:
        if subscriber in self._subscribers:
            self._subscribers.remove(subscriber)

    def publish(self, event: AgentEvent) -> None:
        for subscriber in tuple(self._subscribers):
            subscriber(event)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)
