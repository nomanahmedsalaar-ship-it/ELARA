"""ModelRouter contracts: provider router and brain provider.

These formalize the target-architecture `ModelRouter` module.
"""

from __future__ import annotations

import abc

from elara.contracts import Interface

__all__ = [
    "IModelRouter",
    "IBrainProvider",
]


class IModelRouter(Interface, metaclass=abc.ABCMeta):
    """Provider router for model/tool calls."""

    @abc.abstractmethod
    def register(self, name: str, provider: object) -> None:
        ...

    @abc.abstractmethod
    def generate(self, request: object, provider: str | None = None) -> object:
        ...

    @abc.abstractmethod
    def providers(self) -> list[str]:
        ...


class IBrainProvider(Interface, metaclass=abc.ABCMeta):
    """Provider that generates text from a context request."""

    @abc.abstractmethod
    def generate(self, request: object) -> object:
        ...
