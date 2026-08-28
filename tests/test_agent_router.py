import pytest

from elara.agents.agent import Agent
from elara.agents.router import AgentRouter
from elara.execution.goal import ExecutionGoal


def test_router_selects_matching_agent():
    calculator = Agent(
        name="calculator",
        role="Calculation specialist",
        capabilities=("calculate",),
    )

    router = AgentRouter((calculator,))
    goal = ExecutionGoal("calculate 25 + 25")

    assert router.select(goal) == calculator


def test_router_selects_first_matching_agent():
    first = Agent(
        name="first",
        role="First agent",
        capabilities=("calculate",),
    )
    second = Agent(
        name="second",
        role="Second agent",
        capabilities=("calculate",),
    )

    router = AgentRouter((first, second))

    assert router.select(
        ExecutionGoal("calculate something")
    ) == first


def test_router_rejects_no_agents():
    router = AgentRouter()

    with pytest.raises(RuntimeError, match="No agents registered"):
        router.select(ExecutionGoal("calculate something"))


def test_router_rejects_no_matching_agent():
    agent = Agent(
        name="writer",
        role="Writing specialist",
        capabilities=("writing",),
    )

    router = AgentRouter((agent,))

    with pytest.raises(
        RuntimeError,
        match="No agent can handle goal",
    ):
        router.select(ExecutionGoal("calculate something"))


def test_router_preserves_agent_order():
    writer = Agent(
        name="writer",
        role="Writing specialist",
        capabilities=("write",),
    )
    calculator = Agent(
        name="calculator",
        role="Calculation specialist",
        capabilities=("calculate",),
    )

    router = AgentRouter((writer, calculator))

    assert router.select(
        ExecutionGoal("calculate 10 + 20")
    ).name == "calculator"
