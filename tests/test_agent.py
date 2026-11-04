import pytest

from elara.agents.agent import Agent
from elara.execution.goal import ExecutionGoal


def test_agent_requires_name() -> None:
    with pytest.raises(ValueError, match="Agent name cannot be empty"):
        Agent(
            name="",
            role="assistant",
        )


def test_agent_requires_role() -> None:
    with pytest.raises(ValueError, match="Agent role cannot be empty"):
        Agent(
            name="Researcher",
            role="",
        )


def test_agent_rejects_empty_capability() -> None:
    with pytest.raises(
        ValueError,
        match="Agent capabilities cannot contain empty values",
    ):
        Agent(
            name="Researcher",
            role="Research specialist",
            capabilities=("research", ""),
        )


def test_agent_can_handle_matching_goal() -> None:
    agent = Agent(
        name="Researcher",
        role="Research specialist",
        capabilities=("research", "analysis"),
    )

    goal = ExecutionGoal(
        description="Research the latest AI developments",
    )

    assert agent.can_handle(goal) is True


def test_agent_can_handle_is_case_insensitive() -> None:
    agent = Agent(
        name="Coder",
        role="Software engineering specialist",
        capabilities=("coding",),
    )

    goal = ExecutionGoal(
        description="CODING task for the project",
    )

    assert agent.can_handle(goal) is True


def test_agent_cannot_handle_unrelated_goal() -> None:
    agent = Agent(
        name="Researcher",
        role="Research specialist",
        capabilities=("research",),
    )

    goal = ExecutionGoal(
        description="Calculate 25 multiplied by 4",
    )

    assert agent.can_handle(goal) is False


def test_agent_without_capabilities_cannot_handle_goal() -> None:
    agent = Agent(
        name="General",
        role="General assistant",
    )

    goal = ExecutionGoal(
        description="Research this topic",
    )

    assert agent.can_handle(goal) is False

def test_agent_capability_score_counts_matching_capabilities():
    agent = Agent(
        name="computer",
        role="Computer specialist",
        capabilities=("open", "terminal", "calculate"),
    )

    goal = ExecutionGoal("open terminal and calculate")

    assert agent.capability_score(goal) == 3


def test_agent_capability_score_returns_zero_for_no_match():
    agent = Agent(
        name="writer",
        role="Writing specialist",
        capabilities=("write", "document"),
    )

    goal = ExecutionGoal("calculate something")

    assert agent.capability_score(goal) == 0


def test_agent_can_handle_uses_capability_score():
    agent = Agent(
        name="calculator",
        role="Calculation specialist",
        capabilities=("calculate",),
    )

    assert agent.can_handle(
        ExecutionGoal("calculate 10 + 20")
    )

    assert not agent.can_handle(
        ExecutionGoal("write a document")
    )
