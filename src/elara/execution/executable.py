from elara.execution.bridge import ExecutionBridge
from elara.execution.orchestrator import ExecutionOrchestrator
from elara.execution.plan import ExecutionPlan, ExecutionStep
from elara.execution.state import ExecutionState, ExecutionStatus
from elara.tools.base import ToolResult


class ExecutableOrchestrator(ExecutionOrchestrator):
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

        result = bridge.execute(step)

        if result.success:
            self.complete_current_step()
        else:
            self.fail(result.error or "Tool execution failed")

        return result
