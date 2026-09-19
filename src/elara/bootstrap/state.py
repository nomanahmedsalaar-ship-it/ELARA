from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path

from .bootstrap import BootstrapResult, BootstrapStage


@dataclass(frozen=True)
class BootstrapState:
    stage: str
    success: bool
    ready_for_command: bool
    error: str | None = None
    completed_stages: tuple[str, ...] = ()
    started_at: str | None = None
    updated_at: str | None = None
    recovery_count: int = 0


class BootstrapStateManager:
    def __init__(self, path: str | Path = "data/bootstrap_state.json"):
        self.path = Path(path)

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create_checkpoint(self) -> BootstrapState:
        now = self._now()

        return BootstrapState(
            stage=BootstrapStage.NOT_STARTED.value,
            success=False,
            ready_for_command=False,
            error=None,
            completed_stages=(),
            started_at=now,
            updated_at=now,
            recovery_count=0,
        )

    def from_result(
        self,
        result: BootstrapResult,
        *,
        previous: BootstrapState | None = None,
    ) -> BootstrapState:
        completed = list(
            previous.completed_stages if previous else ()
        )

        stage = result.stage.value

        if result.success and stage not in completed:
            completed.append(stage)

        ready = (
            result.success
            and result.stage == BootstrapStage.READY
            and self.next_stage_from_completed(completed) is None
        )

        return BootstrapState(
            stage=stage,
            success=result.success,
            ready_for_command=ready,
            error=result.error,
            completed_stages=tuple(completed),
            started_at=(
                previous.started_at
                if previous and previous.started_at
                else self._now()
            ),
            updated_at=self._now(),
            recovery_count=(
                previous.recovery_count
                if previous
                else 0
            ),
        )

    def record_stage(
        self,
        stage: BootstrapStage,
        *,
        previous: BootstrapState | None = None,
    ) -> BootstrapState:
        previous = previous or self.load()
        now = self._now()

        state = BootstrapState(
            stage=stage.value,
            success=False,
            ready_for_command=False,
            error=None,
            # Reaching a checkpoint only says that work is about to begin.
            # Completion is recorded separately, after that work succeeds.
            completed_stages=(
                previous.completed_stages if previous else ()
            ),
            started_at=(
                previous.started_at
                if previous and previous.started_at
                else now
            ),
            updated_at=now,
            recovery_count=(
                previous.recovery_count
                if previous
                else 0
            ),
        )

        self.save(state)
        return state

    def complete_stage(
        self,
        stage: BootstrapStage,
        *,
        previous: BootstrapState | None = None,
    ) -> BootstrapState:
        """Persist a stage only after its operation completed successfully."""
        previous = previous or self.load()
        completed = list(
            previous.completed_stages if previous else ()
        )

        if stage.value not in completed:
            completed.append(stage.value)

        now = self._now()
        state = BootstrapState(
            stage=stage.value,
            success=True,
            ready_for_command=(
                stage == BootstrapStage.READY
                and self.next_stage_from_completed(completed) is None
            ),
            error=None,
            completed_stages=tuple(completed),
            started_at=(
                previous.started_at
                if previous and previous.started_at
                else now
            ),
            updated_at=now,
            recovery_count=(
                previous.recovery_count if previous else 0
            ),
        )
        self.save(state)
        return state

    def record_failure(
        self,
        stage: BootstrapStage,
        error: str | None,
        *,
        previous: BootstrapState | None = None,
    ) -> BootstrapState:
        """Persist failure without treating the active stage as complete."""
        previous = previous or self.load()
        now = self._now()
        state = BootstrapState(
            stage=stage.value,
            success=False,
            ready_for_command=False,
            error=error,
            completed_stages=(
                previous.completed_stages if previous else ()
            ),
            started_at=(
                previous.started_at
                if previous and previous.started_at
                else now
            ),
            updated_at=now,
            recovery_count=(
                (previous.recovery_count + 1) if previous else 0
            ),
        )
        self.save(state)
        return state

    def is_stage_completed(
        self,
        state: BootstrapState,
        stage: BootstrapStage,
    ) -> bool:
        return stage.value in state.completed_stages

    def next_stage(
        self,
        state: BootstrapState,
    ) -> BootstrapStage | None:
        return self.next_stage_from_completed(state.completed_stages)

    @staticmethod
    def next_stage_from_completed(
        completed_stages: list[str] | tuple[str, ...],
    ) -> BootstrapStage | None:
        for stage in BootstrapStage:
            if stage in (
                BootstrapStage.NOT_STARTED,
                BootstrapStage.FAILED,
                BootstrapStage.READY,
            ):
                continue
            if stage.value not in completed_stages:
                return stage
        return None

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

        data.setdefault("completed_stages", ())
        data.setdefault("started_at", None)
        data.setdefault("updated_at", None)
        data.setdefault("recovery_count", 0)

        data["completed_stages"] = tuple(
            data["completed_stages"]
        )

        return BootstrapState(**data)

    def is_ready(self) -> bool:
        state = self.load()

        return bool(
            state
            and state.success
            and state.ready_for_command
        )
