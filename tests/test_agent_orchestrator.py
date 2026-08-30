import pytest

from elara.agents.agent import Agent
from elara.agents.orchestrator import AgentOrchestrator
from elara.agents.runtime import AgentRuntime
from elara.agents.registry import AgentRegistry
from elara.execution.goal import ExecutionGoal
from elara.execution.planning_service import ExecutionPlanningService


class FakePlanningService:
    def __init__(self):
        self.goals = []
        self.agent_contexts = []

    def execute(self, goal, agent_context=None):
        self.goals.append(goal)
        self.agent_contexts.append(agent_context)
        return "execution-result"


def make_registry() -> AgentRegistry:
    registry = AgentRegistry()
    registry.register(
        Agent(
            name="calculator",
            role="Calculation specialist",
            capabilities=("calculate",),
        )
    )
    return registry


def test_select_agent():
    registry = make_registry()
    planning_service = FakePlanningService()

    orchestrator = AgentOrchestrator(
        registry=registry,
        planning_service=planning_service,
    )

    goal = ExecutionGoal("calculate 10 + 20")

    agent = orchestrator.select_agent(goal)

    assert agent.name == "calculator"


def test_execute_delegates_to_planning_service():
    registry = make_registry()
    planning_service = FakePlanningService()

    orchestrator = AgentOrchestrator(
        registry=registry,
        planning_service=planning_service,
    )

    goal = ExecutionGoal("calculate 10 + 20")

    result = orchestrator.execute(goal)

    assert result == "execution-result"
    assert planning_service.goals == [goal]
    assert planning_service.agent_contexts[0].agent_name == "calculator"
    assert planning_service.agent_contexts[0].agent_role == (
        "Calculation specialist"
    )
    assert planning_service.agent_contexts[0].capabilities == (
        "calculate",
    )


def test_execute_requires_matching_agent():
    registry = make_registry()
    planning_service = FakePlanningService()

    orchestrator = AgentOrchestrator(
        registry=registry,
        planning_service=planning_service,
    )

    goal = ExecutionGoal("write a document")

    with pytest.raises(
        RuntimeError,
        match="No agent can handle goal",
    ):
        orchestrator.execute(goal)


def test_select_agent_uses_registered_agents():
    registry = AgentRegistry()

    writer = Agent(
        name="writer",
        role="Writing specialist",
        capabilities=("write",),
    )

    registry.register(writer)

    planning_service = FakePlanningService()

    orchestrator = AgentOrchestrator(
        registry=registry,
        planning_service=planning_service,
    )

    assert orchestrator.select_agent(
        ExecutionGoal("write a report")
    ) == writer


def test_execute_does_not_call_planner_when_no_agent_matches():
    registry = make_registry()
    planning_service = FakePlanningService()

    orchestrator = AgentOrchestrator(
        registry=registry,
        planning_service=planning_service,
    )

    with pytest.raises(RuntimeError):
        orchestrator.execute(
            ExecutionGoal("write a report")
        )

    assert planning_service.goals == []

def test_orchestrator_selects_highest_scoring_agent():
    from elara.agents.agent import Agent
    from elara.agents.registry import AgentRegistry
    from elara.agents.router import AgentRouter
    from elara.execution.goal import ExecutionGoal

    basic = Agent(
        name="basic",
        role="Basic specialist",
        capabilities=("calculate",),
    )

    advanced = Agent(
        name="advanced",
        role="Advanced specialist",
        capabilities=("calculate", "open"),
    )

    registry = AgentRegistry()
    registry.register(basic)
    registry.register(advanced)

    router = AgentRouter(registry.list())

    selected = router.select(
        ExecutionGoal("calculate and open")
    )

    assert selected == advanced
