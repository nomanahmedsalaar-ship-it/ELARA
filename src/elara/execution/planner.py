from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan
from elara.execution.feedback import ExecutionFeedback


class ExecutionPlanner:
    def plan(
        self,
        goal: ExecutionGoal,
        execution_feedback: ExecutionFeedback | None = None,
    ) -> ExecutionPlan:
        raise NotImplementedError
