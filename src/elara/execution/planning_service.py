from elara.execution.goal import ExecutionGoal
from elara.execution.context import ExecutionContext
from elara.execution.plan import ExecutionPlan
from elara.execution.plan_validator import ExecutionPlanValidator
from elara.execution.planner import ExecutionPlanner
from elara.execution.service import ExecutionResult, ExecutionService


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

    def plan(self, goal: ExecutionGoal) -> ExecutionPlan:
        plan = self.planner.plan(goal)
        self.validator.validate_or_raise(plan)
        return plan

    def execute(
        self,
        goal: ExecutionGoal,
        context: ExecutionContext | None = None,
    ) -> ExecutionResult:
        plan = self.plan(goal)
        return self.execution_service.execute(plan, context=context)
