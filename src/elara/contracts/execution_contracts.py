"""Execution lifecycle contracts: planners, services, bridge, safety.

These formalize the target-architecture `TaskManager` / execution lifecycle
module set.
"""

from __future__ import annotations

import abc

from elara.contracts.interface import Interface

__all__ = [
    "IExecutionPlanner",
    "IExecutionService",
    "IExecutionBridge",
    "IToolSafetyPolicy",
]


class IExecutionPlanner(Interface, metaclass=abc.ABCMeta):
    """Decomposes a goal into an ordered execution plan."""

    @abc.abstractmethod
    def plan(
        self,
        goal: object,
        execution_feedback: object | None = None,
        agent_context: object | None = None,
    ) -> object:
        """Return an ``ExecutionPlan`` for *goal*."""
        ...


class IExecutionService(Interface, metaclass=abc.ABCMeta):
    """Executes an ordered plan to a result."""

    @abc.abstractmethod
    def execute(
        self,
        plan: object,
        context: object | None = None,
        agent_context: object | None = None,
    ) -> object:
        """Execute *plan*, returning an ``ExecutionResult``."""
        ...


class IExecutionBridge(Interface, metaclass=abc.ABCMeta):
    """Invokes a single plan step (tool dispatch + approvals)."""

    @abc.abstractmethod
    def invoke(self, step: object) -> object:
        """Execute one ``ExecutionStep`` and return a ``ToolResult``."""
        ...

    @abc.abstractmethod
    def provide_approval(self, step_id: str, approved: bool) -> None:
        """Record the user's/owner's approval for *step_id*."""
        ...


class IToolSafetyPolicy(Interface, metaclass=abc.ABCMeta):
    """Three-tier safety categorization (READ_ONLY / CONTROLLED_WRITE / RESTRICTED)."""

    @abc.abstractmethod
    def category(self, tool_name: str) -> str:
        ...

    @abc.abstractmethod
    def requires_approval(self, tool_name: str) -> bool:
        ...
