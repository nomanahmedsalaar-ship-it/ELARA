import pytest

from elara.agents.agent import Agent
from elara.agents.registry import AgentRegistry


def make_agent(name: str) -> Agent:
    return Agent(
        name=name,
        role="Test specialist",
        capabilities=("test",),
    )


def test_registry_starts_empty() -> None:
    registry = AgentRegistry()

    assert registry.list() == ()


def test_registry_registers_agent() -> None:
    registry = AgentRegistry()
    agent = make_agent("Tester")

    registry.register(agent)

    assert registry.get("Tester") is agent


def test_registry_get_is_case_insensitive() -> None:
    registry = AgentRegistry()
    agent = make_agent("Tester")

    registry.register(agent)

    assert registry.get("tester") is agent


def test_registry_returns_none_for_unknown_agent() -> None:
    registry = AgentRegistry()

    assert registry.get("Unknown") is None


def test_registry_rejects_duplicate_agent() -> None:
    registry = AgentRegistry()

    registry.register(make_agent("Tester"))

    with pytest.raises(
        ValueError,
        match="Agent already registered",
    ):
        registry.register(make_agent("Tester"))


def test_registry_duplicate_check_is_case_insensitive() -> None:
    registry = AgentRegistry()

    registry.register(make_agent("Tester"))

    with pytest.raises(
        ValueError,
        match="Agent already registered",
    ):
        registry.register(make_agent("TESTER"))


def test_registry_preserves_registration_order() -> None:
    registry = AgentRegistry()

    first = make_agent("First")
    second = make_agent("Second")

    registry.register(first)
    registry.register(second)

    assert registry.list() == (first, second)
