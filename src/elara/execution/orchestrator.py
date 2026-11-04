from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan
from elara.execution.state import ExecutionState, ExecutionStatus


class ExecutionOrchestrator:
    def __init__(self, plan: ExecutionPlan) -> None:
        self.plan = plan
        self.state = ExecutionState()

    def start(self) -> ExecutionState:
        if self.state.status != ExecutionStatus.PENDING:
            raise RuntimeError("Execution has already started")

        self.state = ExecutionState(
            status=ExecutionStatus.RUNNING,
            current_step_id=self._next_step_id(),
        )

        return self.state

    def complete_current_step(self) -> ExecutionState:
        if self.state.status != ExecutionStatus.RUNNING:
            raise RuntimeError("Execution is not running")

        if self.state.current_step_id is None:
            raise RuntimeError("No current execution step")

        completed = self.state.completed_steps + (
            self.state.current_step_id,
        )

        next_step = self._next_step_id(completed)

        if next_step is None:
            self.state = ExecutionState(
                status=ExecutionStatus.COMPLETED,
                completed_steps=completed,
            )
        else:
            self.state = ExecutionState(
                status=ExecutionStatus.RUNNING,
                current_step_id=next_step,
                completed_steps=completed,
            )

        return self.state

    def fail(self, error: str) -> ExecutionState:
        if self.state.status != ExecutionStatus.RUNNING:
            raise RuntimeError("Execution is not running")

        if not error.strip():
            raise ValueError("Execution failure requires an error")

        self.state = ExecutionState(
            status=ExecutionStatus.FAILED,
            current_step_id=self.state.current_step_id,
            completed_steps=self.state.completed_steps,
            error=error,
        )

        return self.state

    def cancel(self) -> ExecutionState:
        if self.state.status != ExecutionStatus.RUNNING:
            raise RuntimeError("Execution is not running")

        self.state = ExecutionState(
            status=ExecutionStatus.CANCELLED,
            current_step_id=self.state.current_step_id,
            completed_steps=self.state.completed_steps,
        )

        return self.state

    def _next_step_id(
        self,
        completed_steps: tuple[str, ...] = (),
    ) -> str | None:
        completed = set(completed_steps)

        for step in self.plan.steps:
            if step.id in completed:
                continue

            if all(
                dependency in completed
                for dependency in step.depends_on
            ):
                return step.id

        return None
