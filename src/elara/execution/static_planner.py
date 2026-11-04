from elara.agents.context import AgentExecutionContext
from elara.execution.goal import ExecutionGoal
from elara.execution.feedback import ExecutionFeedback
from elara.execution.plan import ExecutionPlan
from elara.execution.planner import ExecutionPlanner


class StaticExecutionPlanner(ExecutionPlanner):
    def __init__(self, plan: ExecutionPlan) -> None:
        self._plan = plan

    def plan(
        self,
        goal: ExecutionGoal,
        execution_feedback: ExecutionFeedback | None = None,
        agent_context: AgentExecutionContext | None = None,
    ) -> ExecutionPlan:
        if goal != self._plan.goal:
            raise ValueError("Execution plan goal does not match requested goal")

        return self._plan
