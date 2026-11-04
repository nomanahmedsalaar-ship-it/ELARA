from dataclasses import dataclass

from elara.execution.feedback import ExecutionFeedback, ExecutionStepFeedback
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

    def to_feedback(self) -> ExecutionFeedback:
        step_ids = list(self.completed_steps)

        if self.current_step_id is not None and len(self.step_results) > len(step_ids):
            step_ids.append(self.current_step_id)

        step_results = tuple(
            ExecutionStepFeedback(
                step_id=step_ids[index] if index < len(step_ids) else None,
                success=result.success,
                output=result.output or None,
                error=result.error,
            )
            for index, result in enumerate(self.step_results)
        )

        return ExecutionFeedback(
            success=self.success,
            status=self.status,
            completed_steps=self.completed_steps,
            current_step_id=self.current_step_id,
            error=self.error,
            step_results=step_results,
        )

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
