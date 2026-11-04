from dataclasses import dataclass

from elara.agents.events import AgentEvent
from elara.agents.signal_bus import AgentSignalBus


@dataclass
class AgentHealthMonitor:
    failures: list[AgentEvent]
    heartbeats: list[AgentEvent]
    alerts: list[str]

    def __init__(self) -> None:
        self.failures = []
        self.heartbeats = []
        self.alerts = []

    def handle(self, event: AgentEvent) -> None:
        if event.event_type == "agent.failed":
            self.failures.append(event)
            self.alerts.append(
                f"AGENT FAILURE: {event.agent_name} - {event.message}"
            )

        elif event.event_type == "agent.heartbeat":
            self.heartbeats.append(event)

    @property
    def healthy(self) -> bool:
        return not self.failures

    @property
    def latest_alert(self) -> str | None:
        return self.alerts[-1] if self.alerts else None

    def attach(self, signal_bus: AgentSignalBus) -> None:
        signal_bus.subscribe(self.handle)
