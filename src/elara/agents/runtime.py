from elara.agents.agent import Agent
from elara.agents.events import AgentEvent
from elara.agents.signal_bus import AgentSignalBus
from elara.agents.status import AgentStatus


class AgentRuntime:
    def __init__(
        self,
        agent: Agent,
        signal_bus: AgentSignalBus | None = None,
    ) -> None:
        self.agent = agent
        self.signal_bus = signal_bus or AgentSignalBus()
        self.status = AgentStatus.CREATED

    def _publish(
        self,
        event_type: str,
        message: str,
        severity: str = "info",
    ) -> None:
        self.signal_bus.publish(
            AgentEvent(
                event_type=event_type,
                agent_name=self.agent.name,
                message=message,
                severity=severity,
            )
        )

    def start(self) -> None:
        if self.status == AgentStatus.RUNNING:
            return

        if self.status not in (
            AgentStatus.CREATED,
            AgentStatus.IDLE,
            AgentStatus.COMPLETED,
        ):
            raise RuntimeError(
                f"Cannot start agent from state: {self.status.value}"
            )

        self.status = AgentStatus.RUNNING

        self._publish(
            "agent.started",
            f"{self.agent.name} started",
        )

    def heartbeat(self, message: str = "Agent healthy") -> None:
        if self.status != AgentStatus.RUNNING:
            raise RuntimeError("Agent must be running")

        self._publish(
            "agent.heartbeat",
            message,
        )

    def complete(self, message: str = "Agent completed") -> None:
        if self.status != AgentStatus.RUNNING:
            raise RuntimeError("Agent must be running")

        self.status = AgentStatus.COMPLETED

        self._publish(
            "agent.completed",
            message,
        )

    def fail(self, message: str) -> None:
        if self.status != AgentStatus.RUNNING:
            raise RuntimeError("Agent must be running")

        self.status = AgentStatus.FAILED

        self._publish(
            "agent.failed",
            message,
            severity="red",
        )
