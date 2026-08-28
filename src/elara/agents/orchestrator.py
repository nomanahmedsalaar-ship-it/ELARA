from elara.agents.agent import Agent
from elara.agents.context import AgentExecutionContext
from elara.agents.registry import AgentRegistry
from elara.agents.router import AgentRouter
from elara.execution.goal import ExecutionGoal
from elara.execution.service import ExecutionResult
from elara.execution.planning_service import ExecutionPlanningService


class AgentOrchestrator:
    def __init__(
        self,
        registry: AgentRegistry,
        planning_service: ExecutionPlanningService,
    ) -> None:
        self.registry = registry
        self.planning_service = planning_service

    def select_agent(self, goal: ExecutionGoal) -> Agent:
        router = AgentRouter(self.registry.list())
        return router.select(goal)

    def build_agent_context(
        self,
        agent: Agent,
    ) -> AgentExecutionContext:
        return AgentExecutionContext(
            agent_name=agent.name,
            agent_role=agent.role,
            capabilities=agent.capabilities,
        )

    def execute(self, goal: ExecutionGoal) -> ExecutionResult:
        agent = self.select_agent(goal)
        agent_context = self.build_agent_context(agent)
        return self.planning_service.execute(
            goal,
            agent_context=agent_context,
        )
