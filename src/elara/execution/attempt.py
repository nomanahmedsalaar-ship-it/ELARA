from dataclasses import dataclass

from elara.execution.outcome import ExecutionOutcome
from elara.execution.plan import ExecutionPlan
from elara.tools.base import ToolResult


@dataclass(frozen=True)
class ExecutionAttempt:
    number: int
    plan: ExecutionPlan
    outcome: ExecutionOutcome

    def __post_init__(self) -> None:
        if self.number < 0:
            raise ValueError("Execution attempt number cannot be negative")

    @property
    def results(self) -> tuple[ToolResult, ...]:
        return self.outcome.step_results
