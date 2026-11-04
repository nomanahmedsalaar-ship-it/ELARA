from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path

from .bootstrap import BootstrapResult, BootstrapStage

# Upper bound for repeated failed bootstrap recovery attempts.  Once
# reached, the bootstrap enters a terminal FAILED state and recovery
# stops re-running it.  Reset by deleting the state file (a fresh
# create_checkpoint starts with recovery_count 0).
MAX_RECOVERY_ATTEMPTS = 5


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
    recovery_exhausted: bool = False


class BootstrapStateManager:
    def __init__(
        self,
        path: str | Path = "data/bootstrap_state.json",
        max_recovery_attempts: int = MAX_RECOVERY_ATTEMPTS,
    ):
        self.path = Path(path)
        self.max_recovery_attempts = max_recovery_attempts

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

            # Success resets the recovery counter; failure preserves it.
            if result.success:
                recovery_count = 0
                recovery_exhausted = False
            else:
                recovery_count = (
                    previous.recovery_count if previous else 0
                )
                recovery_exhausted = (
                    previous.recovery_exhausted if previous else False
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
                recovery_count=recovery_count,
                recovery_exhausted=recovery_exhausted,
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
                recovery_exhausted=(
                    previous.recovery_exhausted if previous else False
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
                recovery_exhausted=(
                    previous.recovery_exhausted if previous else False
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

        count = (
            previous.recovery_count + 1 if previous else 1
        )
        exhausted = count >= self.max_recovery_attempts

        terminal_error = error
        if exhausted:
            terminal_error = (
                (
                    f"Bootstrap recovery exhausted after "
                    f"{count} attempts. "
                    f"Delete the state file to start fresh, or fix the "
                    f"underlying error: {error}"
                )
            )

        # A terminal failure parks the bootstrap at the FAILED stage so
        # that next_stage() finds nothing left to resume.
        terminal_stage = (
            BootstrapStage.FAILED if exhausted else stage
        )

        now = self._now()
        state = BootstrapState(
            stage=terminal_stage.value,
            success=False,
            ready_for_command=False,
            error=terminal_error,
            completed_stages=(
                previous.completed_stages if previous else ()
            ),
            started_at=(
                previous.started_at
                if previous and previous.started_at
                else now
            ),
            updated_at=now,
            recovery_count=count,
            recovery_exhausted=exhausted,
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
            data.setdefault("recovery_exhausted", False)

            data["completed_stages"] = tuple(
                data["completed_stages"]
            )

            state = BootstrapState(**data)

            # Legacy state without recovery_exhausted: derive it from count.
            if (
                not state.recovery_exhausted
                and state.recovery_count >= self.max_recovery_attempts
            ):
                state = replace(
                    state,
                    recovery_exhausted=True,
                    stage=BootstrapStage.FAILED.value,
                )

            return state

    def is_ready(self) -> bool:
        state = self.load()

        return bool(
            state
            and state.success
            and state.ready_for_command
        )
