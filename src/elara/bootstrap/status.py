from dataclasses import dataclass
from pathlib import Path
import json


@dataclass
class BootstrapStatus:
    exists: bool
    stage: str
    success: bool
    ready_for_command: bool
    error: str | None = None
    recovery_count: int = 0
    recovery_exhausted: bool = False


class BootstrapStatusService:
    def __init__(self, state_path="data/bootstrap_state.json"):
        self.state_path = Path(state_path)

    def get_status(self) -> BootstrapStatus:
        if not self.state_path.exists():
            return BootstrapStatus(
                exists=False,
                stage="not_started",
                success=False,
                ready_for_command=False,
            )

        try:
            data = json.loads(
                self.state_path.read_text(encoding="utf-8")
            )

            return BootstrapStatus(
                exists=True,
                stage=str(data.get("stage", "unknown")),
                success=bool(data.get("success", False)),
                ready_for_command=bool(
                    data.get("ready_for_command", False)
                ),
                error=data.get("error"),
                recovery_count=data.get("recovery_count", 0),
                recovery_exhausted=data.get("recovery_exhausted", False),
            )

        except (OSError, ValueError, TypeError) as exc:
            return BootstrapStatus(
                exists=True,
                stage="corrupted",
                success=False,
                ready_for_command=False,
                error=str(exc),
            )

    def needs_recovery(self) -> bool:
        status = self.get_status()

        if status.recovery_exhausted:
            return False

        return status.stage in {"failed", "corrupted"} or (
            status.exists and not status.ready_for_command
        )
