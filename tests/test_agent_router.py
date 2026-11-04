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

def test_router_selects_highest_capability_score():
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

    router = AgentRouter((basic, advanced))

    selected = router.select(
        ExecutionGoal("calculate and open")
    )

    assert selected == advanced


def test_router_preserves_registration_order_on_score_tie():
    first = Agent(
        name="first",
        role="First specialist",
        capabilities=("calculate", "open"),
    )

    second = Agent(
        name="second",
        role="Second specialist",
        capabilities=("calculate", "open"),
    )

    router = AgentRouter((first, second))

    selected = router.select(
        ExecutionGoal("calculate and open")
    )

    assert selected == first
