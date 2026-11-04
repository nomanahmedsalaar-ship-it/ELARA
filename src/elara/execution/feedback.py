from dataclasses import dataclass

from elara.execution.state import ExecutionStatus

MAX_FORMATTED_VALUE_LENGTH = 200
TRUNCATION_MARKER = "...[truncated]"


def _format_value(value: str | None) -> str:
    if not value:
        return "none"

    if len(value) <= MAX_FORMATTED_VALUE_LENGTH:
        return value

    prefix_length = MAX_FORMATTED_VALUE_LENGTH - len(TRUNCATION_MARKER)
    return value[:prefix_length] + TRUNCATION_MARKER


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

    def format(self) -> str:
        lines = [
            f"Success: {self.success}",
            f"Status: {self.status.value}",
            "Completed steps: "
            f"{', '.join(self.completed_steps) if self.completed_steps else 'none'}",
            f"Current step: {self.current_step_id or 'none'}",
            f"Error: {_format_value(self.error)}",
            "Step results:",
        ]

        lines.extend(
            f"- {result.step_id or 'unknown'}: "
            f"success={result.success}; "
            f"output={_format_value(result.output)}; "
            f"error={_format_value(result.error)}"
            for result in self.step_results
        )

        return "\n".join(lines)

    @property
    def final_output(self) -> str | None:
        if not self.success or not self.step_results:
            return None

        return self.step_results[-1].output
