"""AgentCore contracts: agents, registry, runtime.

These formalize the target-architecture `AgentCore` module.
"""

from __future__ import annotations

import abc

from elara.contracts.interface import Interface

__all__ = [
    "IAgent",
    "IAgentRegistry",
    "IAgentRuntime",
    "AgentStatus",
]


class IAgent(Interface, metaclass=abc.ABCMeta):
    """An agent definition: name, role, and capability set."""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        ...

    @property
    @abc.abstractmethod
    def role(self) -> str:
        ...

    @property
    @abc.abstractmethod
    def capabilities(self) -> tuple[str, ...]:
        ...

    @abc.abstractmethod
    def capability_score(self, goal: object) -> int:
        """How well this agent matches the capabilities required by *goal*."""
        ...

    @abc.abstractmethod
    def can_handle(self, goal: object) -> bool:
        """True when this agent can contribute to the given goal."""
        ...


class IAgentRegistry(Interface, metaclass=abc.ABCMeta):
    """Registry of named agents."""

    @abc.abstractmethod
    def register(self, agent: object) -> None:
        ...

    @abc.abstractmethod
    def get(self, name: str) -> object | None:
        ...

    @abc.abstractmethod
    def list(self) -> list[object]:
        ...


class IAgentRuntime(Interface, metaclass=abc.ABCMeta):
    """Lifecycle + health surface for a single agent."""

    @abc.abstractmethod
    def start(self) -> None:
        ...

    @abc.abstractmethod
    def heartbeat(self, message: str) -> None:
        ...

    @abc.abstractmethod
    def complete(self, message: str) -> None:
        ...

    @abc.abstractmethod
    def fail(self, message: str) -> None:
        ...


class AgentStatus:
    """Lifecycle states for an agent runtime."""

    CREATED = "created"
    RUNNING = "running"
    IDLE = "idle"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
