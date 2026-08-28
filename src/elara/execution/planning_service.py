from elara.execution.goal import ExecutionGoal
from elara.execution.context import ExecutionContext
from elara.execution.plan import ExecutionPlan
from elara.execution.plan_validator import ExecutionPlanValidator
from elara.execution.planner import ExecutionPlanner
from elara.execution.service import ExecutionResult, ExecutionService
from elara.agents.context import AgentExecutionContext


class ExecutionPlanningService:
    def __init__(
        self,
        planner: ExecutionPlanner,
        validator: ExecutionPlanValidator,
        execution_service: ExecutionService,
    ) -> None:
        self.planner = planner
        self.validator = validator
        self.execution_service = execution_service

    def plan(
        self,
        goal: ExecutionGoal,
        agent_context: AgentExecutionContext | None = None,
    ) -> ExecutionPlan:
        if agent_context is None:
            plan = self.planner.plan(goal)
        else:
            plan = self.planner.plan(
                goal,
                agent_context=agent_context,
            )
        self.validator.validate_or_raise(plan)
        return plan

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
