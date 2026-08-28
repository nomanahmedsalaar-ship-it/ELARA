from elara.execution.feedback import ExecutionFeedback
from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan
from elara.execution.plan_validator import ExecutionPlanValidator
from elara.execution.planner import ExecutionPlanner


class ExecutionReplanningService:
    def __init__(
        self,
        planner: ExecutionPlanner,
        validator: ExecutionPlanValidator,
    ) -> None:
        self.planner = planner
        self.validator = validator

    def replan(
        self,
        goal: ExecutionGoal,
        previous_feedback: ExecutionFeedback,
    ) -> ExecutionPlan:
        proposed_plan = self.planner.plan(
            goal,
            execution_feedback=previous_feedback,
        )

        self.validator.validate_or_raise(proposed_plan)

        if proposed_plan.goal != goal:
            raise ValueError("Execution plan goal does not match requested goal")

        return proposed_plan