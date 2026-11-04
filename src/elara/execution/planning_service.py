from elara.execution.goal import ExecutionGoal
from elara.execution.context import ExecutionContext
from elara.execution.feedback import ExecutionFeedback
from elara.execution.plan import ExecutionPlan
from elara.execution.plan_validator import ExecutionPlanValidator
from elara.execution.planner import ExecutionPlanner
from elara.execution.service import ExecutionResult, ExecutionService
from elara.execution.state import ExecutionStatus
from elara.agents.context import AgentExecutionContext


class ExecutionPlanningService:
    def __init__(
        self,
        planner: ExecutionPlanner,
        validator: ExecutionPlanValidator,
        execution_service: ExecutionService,
        max_validation_retries: int = 1,
    ) -> None:
        if max_validation_retries < 0:
            raise ValueError("max_validation_retries must be non-negative")

        self.planner = planner
        self.validator = validator
        self.execution_service = execution_service
        self.max_validation_retries = max_validation_retries

    def plan(
        self,
        goal: ExecutionGoal,
        agent_context: AgentExecutionContext | None = None,
    ) -> ExecutionPlan:
        feedback = None

        for attempt in range(self.max_validation_retries + 1):
            if feedback is None:
                if agent_context is None:
                    plan = self.planner.plan(goal)
                else:
                    plan = self.planner.plan(
                        goal,
                        agent_context=agent_context,
                    )
            else:
                plan = self.planner.plan(
                    goal,
                    execution_feedback=feedback,
                    agent_context=agent_context,
                )

            errors = self.validator.validate(plan)

            if not errors:
                return plan

            if attempt >= self.max_validation_retries:
                raise ValueError("; ".join(errors))

            feedback = ExecutionFeedback(
                success=False,
                status=ExecutionStatus.FAILED,
                error="Plan validation failed: " + "; ".join(errors),
            )

        raise RuntimeError("Execution planning retry loop exited unexpectedly")

    def execute(
        self,
        goal: ExecutionGoal,
        context: ExecutionContext | None = None,
        agent_context: AgentExecutionContext | None = None,
    ) -> ExecutionResult:
        plan = self.plan(
            goal,
            agent_context=agent_context,
        )
        return self.execution_service.execute(plan, context=context)
