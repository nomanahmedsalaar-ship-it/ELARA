from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class ElaraState:
    online: bool = False
    mode: str = "offline"
    active_task: str | None = None
    started_at: datetime | None = None
    updated_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class StateManager:
    def __init__(self) -> None:
        self.state = ElaraState()

    def set_online(self) -> None:
        now = datetime.now(timezone.utc)
        self.state.online = True
        self.state.mode = "online"
        self.state.started_at = now
        self.state.updated_at = now

    def set_offline(self) -> None:
        self.state.online = False
        self.state.mode = "offline"
        self.state.active_task = None
        self.state.updated_at = datetime.now(timezone.utc)

    def set_task(self, task: str | None) -> None:
        self.state.active_task = task
        self.state.updated_at = datetime.now(timezone.utc)
