from dataclasses import dataclass, field

from elara.agents.context import AgentExecutionContext
from elara.execution.bridge import ExecutionBridge
from elara.execution.context import ExecutionContext
from elara.execution.executable import ExecutableOrchestrator
from elara.execution.attempt import ExecutionAttempt
from elara.execution.outcome import ExecutionOutcome
from elara.execution.plan import ExecutionPlan
from elara.execution.plan_validator import ExecutionPlanValidator
from elara.execution.replanning_service import ExecutionReplanningService
from elara.execution.state import ExecutionState, ExecutionStatus
from elara.execution.verifier import ExecutionVerifier
from elara.tools.base import ToolResult


@dataclass(frozen=True)
class ExecutionResult:
    state: ExecutionState
    results: tuple[ToolResult, ...] = ()
    context: ExecutionContext = field(kw_only=True)
    attempts: tuple[ExecutionAttempt, ...] = field(
        default=(),
        kw_only=True,
    )

    @property
    def outcome(self) -> ExecutionOutcome:
        if self.attempts:
            return self.attempts[-1].outcome

        return ExecutionOutcome.from_execution(self.state, self.results)


class ExecutionService:
    def __init__(
        self,
        bridge: ExecutionBridge,
        validator: ExecutionPlanValidator | None = None,
        replanning_service: ExecutionReplanningService | None = None,
        max_replan_attempts: int = 0,
        verifier: ExecutionVerifier | None = None,
    ) -> None:
        if max_replan_attempts < 0:
            raise ValueError("max_replan_attempts cannot be negative")

        self.bridge = bridge
        self.validator = (
            validator
            if validator is not None
            else ExecutionPlanValidator()
        )
        self.replanning_service = replanning_service
        self.max_replan_attempts = max_replan_attempts
        self.verifier = verifier if verifier is not None else ExecutionVerifier()

    def execute(
        self,
        plan: ExecutionPlan,
        context: ExecutionContext | None = None,
        agent_context: AgentExecutionContext | None = None,
    ) -> ExecutionResult:
        original_goal = plan.goal
        self.validator.validate_or_raise(plan)

        execution_context = (
            context if context is not None else ExecutionContext()
        )

        current_result = self._execute_plan(
            plan,
            execution_context,
        )

        attempts = [
            ExecutionAttempt(
                number=0,
                plan=plan,
                outcome=current_result.outcome,
            )
        ]

        replan_attempts = 0

        while (
            not current_result.outcome.success
            and self.replanning_service is not None
            and replan_attempts < self.max_replan_attempts
        ):
            proposed_plan = self.replanning_service.replan(
                original_goal,
                current_result.outcome.to_feedback(),
                agent_context=agent_context,
            )

            self.validator.validate_or_raise(proposed_plan)

            if proposed_plan.goal != original_goal:
                raise ValueError(
                    "Execution plan goal does not match requested goal"
                )

            plan = proposed_plan
            current_result = self._execute_plan(
                plan,
                ExecutionContext(),
            )

            attempts.append(
                ExecutionAttempt(
                    number=len(attempts),
                    plan=plan,
                    outcome=current_result.outcome,
                )
            )

            replan_attempts += 1

        return ExecutionResult(
            state=current_result.state,
            results=current_result.results,
            context=current_result.context,
            attempts=tuple(attempts),
        )

    def _execute_plan(
        self,
        plan: ExecutionPlan,
        context: ExecutionContext,
    ) -> ExecutionResult:
        orchestrator = ExecutableOrchestrator(
            plan,
            context=context,
        )

        orchestrator.start()
        results: list[ToolResult] = []

        while orchestrator.state.status == ExecutionStatus.RUNNING:
            result = orchestrator.execute_current_step(self.bridge)
            results.append(result)

        execution_result = ExecutionResult(
            state=orchestrator.state,
            results=tuple(results),
            context=context,
        )

        verification = self.verifier.verify(
            plan.goal,
            execution_result.outcome,
        )

        if verification.verified:
            return execution_result

        error = verification.reason or "Execution verification failed."

        failed_state = ExecutionState(
            status=ExecutionStatus.FAILED,
            current_step_id=execution_result.state.current_step_id,
            completed_steps=execution_result.state.completed_steps,
            error=error,
        )

        return ExecutionResult(
            state=failed_state,
            results=execution_result.results,
            context=execution_result.context,
        )
