from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class AgentEvent:
    event_type: str
    agent_name: str
    message: str
    severity: str = "info"
    timestamp: datetime | None = None

    def __post_init__(self) -> None:
        if not self.event_type.strip():
            raise ValueError("Event type cannot be empty")

        if not self.agent_name.strip():
            raise ValueError("Agent name cannot be empty")

        if not self.message.strip():
            raise ValueError("Event message cannot be empty")

        if not self.severity.strip():
            raise ValueError("Event severity cannot be empty")

        if self.timestamp is None:
            object.__setattr__(
                self,
                "timestamp",
                datetime.now(timezone.utc),
            )
