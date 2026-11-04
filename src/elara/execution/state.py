from dataclasses import dataclass
from enum import Enum


class ExecutionStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class ExecutionState:
    status: ExecutionStatus = ExecutionStatus.PENDING
    current_step_id: str | None = None
    completed_steps: tuple[str, ...] = ()
    error: str | None = None

    def __post_init__(self) -> None:
        if self.current_step_id is not None and not self.current_step_id.strip():
            raise ValueError("Current step id cannot be empty")

        if any(not step_id.strip() for step_id in self.completed_steps):
            raise ValueError("Completed step ids cannot contain empty values")

        if self.status == ExecutionStatus.FAILED:
            if not self.error or not self.error.strip():
                raise ValueError("Failed execution requires an error")

        if self.status != ExecutionStatus.FAILED and self.error is not None:
            raise ValueError(
                "Execution error is only valid for failed executions"
            )
