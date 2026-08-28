from elara.agents.agent import Agent
from elara.agents.registry import AgentRegistry
from elara.agents.router import AgentRouter
from elara.execution.goal import ExecutionGoal
from elara.execution.service import ExecutionResult, ExecutionService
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

    def execute(self, goal: ExecutionGoal) -> ExecutionResult:
        self.select_agent(goal)
        return self.planning_service.execute(goal)
