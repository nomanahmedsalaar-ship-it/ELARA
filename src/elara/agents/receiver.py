from elara.agents.events import AgentEvent


class MainSignalReceiver:
    def __init__(self) -> None:
        self.events: list[AgentEvent] = []
        self.failures: list[AgentEvent] = []

    def receive(self, event: AgentEvent) -> None:
        self.events.append(event)

        if event.severity == "red" or event.event_type == "agent.failed":
            self.failures.append(event)

    @property
    def has_failures(self) -> bool:
        return bool(self.failures)

    @property
    def latest_failure(self) -> AgentEvent | None:
        if not self.failures:
            return None
        return self.failures[-1]
