from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan


class ExecutionPlanner:
    def plan(self, goal: ExecutionGoal) -> ExecutionPlan:
        raise NotImplementedError
