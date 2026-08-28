from dataclasses import dataclass

from elara.execution.state import ExecutionState, ExecutionStatus
from elara.tools.base import ToolResult


@dataclass(frozen=True)
class ExecutionOutcome:
    status: ExecutionStatus
    completed_steps: tuple[str, ...] = ()
    current_step_id: str | None = None
    error: str | None = None
    step_results: tuple[ToolResult, ...] = ()

    @property
    def success(self) -> bool:
        return self.status == ExecutionStatus.COMPLETED

    @classmethod
    def from_execution(
        cls,
        state: ExecutionState,
        results: tuple[ToolResult, ...],
    ) -> "ExecutionOutcome":
        return cls(
            status=state.status,
            completed_steps=state.completed_steps,
            current_step_id=state.current_step_id,
            error=state.error,
            step_results=results,
        )
