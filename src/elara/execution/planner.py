from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan
from elara.execution.feedback import ExecutionFeedback
from elara.agents.context import AgentExecutionContext


class ExecutionPlanner:
    def plan(
        self,
        goal: ExecutionGoal,
        execution_feedback: ExecutionFeedback | None = None,
        agent_context: AgentExecutionContext | None = None,
    ) -> ExecutionPlan:
        raise NotImplementedError
