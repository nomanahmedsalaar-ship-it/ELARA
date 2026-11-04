from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class ServerHealthMonitor:
    online: bool = False
    failures: list[str] = field(default_factory=list)
    last_heartbeat: datetime | None = None

    def heartbeat(self) -> None:
        self.online = True
        self.last_heartbeat = datetime.now()

    def report_failure(self, message: str) -> None:
        self.online = False
        self.failures.append(message)

    @property
    def healthy(self) -> bool:
        return self.online and not self.failures

    @property
    def latest_failure(self) -> str | None:
        return self.failures[-1] if self.failures else None
