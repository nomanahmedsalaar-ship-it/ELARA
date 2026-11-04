from dataclasses import replace

from elara.execution.bridge import ExecutionBridge
from elara.execution.context import ExecutionContext
from elara.execution.orchestrator import ExecutionOrchestrator
from elara.execution.plan import ExecutionPlan
from elara.execution.state import ExecutionStatus
from elara.tools.base import ToolResult


class ExecutableOrchestrator(ExecutionOrchestrator):
    def __init__(
        self,
        plan: ExecutionPlan,
        context: ExecutionContext | None = None,
    ) -> None:
        super().__init__(plan)
        self.context = context if context is not None else ExecutionContext()

    def execute_current_step(
        self,
        bridge: ExecutionBridge,
    ) -> ToolResult:
        if self.state.status != ExecutionStatus.RUNNING:
            raise RuntimeError("Execution is not running")

        if self.state.current_step_id is None:
            raise RuntimeError("No current execution step")

        step = next(
            step
            for step in self.plan.steps
            if step.id == self.state.current_step_id
        )

        resolved_step = replace(
            step,
            arguments=tuple(
                (name, self.context.resolve(value))
                for name, value in step.arguments
            ),
        )

        result = bridge.execute(resolved_step)

        self.context.record(step.id, result)

        if result.success:
            self.complete_current_step()
        else:
            self.fail(result.error or "Tool execution failed")

        return result
