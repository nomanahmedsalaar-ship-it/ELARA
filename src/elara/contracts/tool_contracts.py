"""ToolRuntime contracts: tools, registry, executor, approval.

These formalize the target-architecture `ToolRuntime` module.
"""

from __future__ import annotations

import abc

from elara.contracts.interface import Interface

__all__ = [
    "ITool",
    "IToolRegistry",
    "IToolExecutor",
    "IApprovalManager",
    "IToolSafetyPolicy",
    "ToolCategory",
]


class ToolCategory:
    """Three-tier safety categorization (ELARA target architecture 4.1)."""

    READ_ONLY = "READ_ONLY"
    CONTROLLED_WRITE = "CONTROLLED_WRITE"
    RESTRICTED = "RESTRICTED"


class ITool(Interface, metaclass=abc.ABCMeta):
    """A callable tool with a description."""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        ...

    @property
    @abc.abstractmethod
    def schema(self) -> object:
        ...

    @abc.abstractmethod
    def execute(self, **kwargs: object) -> object:
        ...


class IToolRegistry(Interface, metaclass=abc.ABCMeta):
    """Registry of named tools."""

    @abc.abstractmethod
    def register(self, tool: ITool) -> None:
        ...

    @abc.abstractmethod
    def get(self, name: str) -> ITool | None:
        ...

    @abc.abstractmethod
    def list(self) -> list[ITool]:
        ...


class IToolExecutor(Interface, metaclass=abc.ABCMeta):
    """Executes a tool by name with arguments."""

    @abc.abstractmethod
    def execute(self, tool_name: str, arguments: dict[str, object]) -> object:
        ...


class IApprovalManager(Interface, metaclass=abc.ABCMeta):
    """Approval / consent gate for sensitive actions."""

    @abc.abstractmethod
    def create_request(self, tool_name: str) -> object:
        ...

    @abc.abstractmethod
    def provide_approval(self, request_id: str, decision: object) -> None:
        ...

    @abc.abstractmethod
    def is_approved(self, request_id: str) -> bool:
        ...

    @abc.abstractmethod
    def revocation(self, request_id: str) -> None:
        """Explicitly revoke a pending approval request."""
        ...


class IToolSafetyPolicy(Interface, metaclass=abc.ABCMeta):
    """Three-tier safety categorization (READ_ONLY / CONTROLLED_WRITE / RESTRICTED)."""

    @abc.abstractmethod
    def category(self, tool_name: str) -> str:
        ...

    @abc.abstractmethod
    def requires_approval(self, tool_name: str) -> bool:
        ...
