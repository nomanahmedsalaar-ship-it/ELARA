from dataclasses import dataclass, field

from elara.execution.bridge import ExecutionBridge
from elara.execution.context import ExecutionContext
from elara.execution.executable import ExecutableOrchestrator
from elara.execution.outcome import ExecutionOutcome
from elara.execution.plan import ExecutionPlan
from elara.execution.plan_validator import ExecutionPlanValidator
from elara.execution.state import ExecutionState, ExecutionStatus
from elara.tools.base import ToolResult


@dataclass(frozen=True)
class ExecutionResult:
    state: ExecutionState
    results: tuple[ToolResult, ...] = ()
    context: ExecutionContext = field(kw_only=True)

    @property
    def outcome(self) -> ExecutionOutcome:
        return ExecutionOutcome.from_execution(self.state, self.results)


class ExecutionService:
    def __init__(
        self,
        bridge: ExecutionBridge,
        validator: ExecutionPlanValidator | None = None,
    ) -> None:
        self.bridge = bridge
        self.validator = validator if validator is not None else ExecutionPlanValidator()

    def execute(
        self,
        plan: ExecutionPlan,
        context: ExecutionContext | None = None,
    ) -> ExecutionResult:
        self.validator.validate_or_raise(plan)
        execution_context = context if context is not None else ExecutionContext()
        orchestrator = ExecutableOrchestrator(plan, context=execution_context)
        orchestrator.start()

        results: list[ToolResult] = []

        while orchestrator.state.status == ExecutionStatus.RUNNING:
            result = orchestrator.execute_current_step(self.bridge)
            results.append(result)

        return ExecutionResult(
            state=orchestrator.state,
            results=tuple(results),
            context=execution_context,
        )
