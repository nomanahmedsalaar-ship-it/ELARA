from dataclasses import dataclass

from elara.execution.bridge import ExecutionBridge
from elara.execution.executable import ExecutableOrchestrator
from elara.execution.plan import ExecutionPlan
from elara.execution.state import ExecutionState, ExecutionStatus
from elara.tools.base import ToolResult


@dataclass(frozen=True)
class ExecutionResult:
    state: ExecutionState
    results: tuple[ToolResult, ...] = ()


class ExecutionService:
    def __init__(self, bridge: ExecutionBridge) -> None:
        self.bridge = bridge

    def execute(self, plan: ExecutionPlan) -> ExecutionResult:
        orchestrator = ExecutableOrchestrator(plan)
        orchestrator.start()

        results: list[ToolResult] = []

        while orchestrator.state.status == ExecutionStatus.RUNNING:
            result = orchestrator.execute_current_step(self.bridge)
            results.append(result)

        return ExecutionResult(
            state=orchestrator.state,
            results=tuple(results),
        )
