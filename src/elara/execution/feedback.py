from dataclasses import dataclass

from elara.execution.state import ExecutionStatus


@dataclass(frozen=True)
class ExecutionStepFeedback:
    step_id: str | None
    success: bool
    output: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class ExecutionFeedback:
    success: bool
    status: ExecutionStatus
    completed_steps: tuple[str, ...] = ()
    current_step_id: str | None = None
    error: str | None = None
    step_results: tuple[ExecutionStepFeedback, ...] = ()

    @property
    def final_output(self) -> str | None:
        if not self.success or not self.step_results:
            return None

        return self.step_results[-1].output
