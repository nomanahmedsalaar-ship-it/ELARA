from dataclasses import asdict, dataclass
import json
from pathlib import Path

from .bootstrap import BootstrapResult, BootstrapStage


@dataclass(frozen=True)
class BootstrapState:
    stage: str
    success: bool
    ready_for_command: bool
    error: str | None = None


class BootstrapStateManager:
    def __init__(self, path: str | Path = "data/bootstrap_state.json"):
        self.path = Path(path)

    def from_result(self, result: BootstrapResult) -> BootstrapState:
        return BootstrapState(
            stage=result.stage.value,
            success=result.success,
            ready_for_command=(
                result.success
                and result.stage == BootstrapStage.READY
            ),
            error=result.error,
        )

    def save(self, state: BootstrapState) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)

        self.path.write_text(
            json.dumps(
                asdict(state),
                indent=2,
            ),
            encoding="utf-8",
        )

        return self.path

    def load(self) -> BootstrapState | None:
        if not self.path.exists():
            return None

        data = json.loads(
            self.path.read_text(encoding="utf-8")
        )

        return BootstrapState(**data)

    def is_ready(self) -> bool:
        state = self.load()

        return bool(
            state
            and state.success
            and state.ready_for_command
        )
