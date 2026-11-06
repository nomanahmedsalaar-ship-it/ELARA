"""MemoryEngine contracts: layered memory store, retriever, writer.

These formalize the target-architecture `MemoryEngine` module.
"""

from __future__ import annotations

import abc

from elara.contracts.interface import Interface

__all__ = [
    "IMemoryStore",
    "IMemoryRetriever",
    "IMemoryWriter",
    "MemoryLayer",
    "MemoryPriority",
]


class MemoryLayer:
    """Tagged memory layers (working / episodic / semantic / profile)."""

    WORKING = "working"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROFILE = "profile"


class MemoryPriority:
    """Priority used when consolidating/conserving memory."""

    LOW = 0
    MEDIUM = 1
    HIGH = 2
    CRITICAL = 3


class IMemoryStore(Interface, metaclass=abc.ABCMeta):
    """Layered memory storage."""

    @abc.abstractmethod
    def save(self, memory: object) -> None:
        ...

    @abc.abstractmethod
    def all(self) -> list[object]:
        ...

    @abc.abstractmethod
    def search(self, query: str) -> list[object]:
        ...


class IMemoryRetriever(Interface, metaclass=abc.ABCMeta):
    """Contextual memory retrieval."""

    @abc.abstractmethod
    def search(self, query: str) -> list[object]:
        ...

    @abc.abstractmethod
    def search_by_intent(self, intent: object) -> list[object]:
        ...


class IMemoryWriter(Interface, metaclass=abc.ABCMeta):
    """Writes a memory into the appropriate layer."""

    @abc.abstractmethod
    def save(self, content: str, memory_type: str, category: str) -> None:
        ...
