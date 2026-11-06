"""Skills Engine contracts."""

from __future__ import annotations

import abc
from typing import Any

from elara.contracts.interface import Interface

__all__ = [
    "ISkillsEngine",
    "ISkillRegistry",
    "SkillManifest",
    "SkillState",
]


class ISkillRegistry(Interface, metaclass=abc.ABCMeta):
    """Registry for skill discovery, loading, and lifecycle."""

    @abc.abstractmethod
    def discover(self) -> list[SkillManifest]:
        ...

    @abc.abstractmethod
    def load(self, name_or_id: str) -> Any:  # Skill
        ...

    @abc.abstractmethod
    def unload(self, name_or_id: str, *, force: bool = False) -> bool:
        ...

    @abc.abstractmethod
    def get(self, name_or_id: str) -> Any | None:  # Skill
        ...

    @abc.abstractmethod
    def list_loaded(self) -> list[Any]:  # list[Skill]
        ...

    @abc.abstractmethod
    def list_all(self) -> list[Any]:  # list[Skill]
        ...

    @abc.abstractmethod
    def install(self, source_path: str, *, overwrite: bool = False) -> SkillManifest:
        ...

    @abc.abstractmethod
    def uninstall(self, name_or_id: str) -> bool:
        ...


class ISkillsEngine(Interface, metaclass=abc.ABCMeta):
    """Top-level skills orchestration."""

    @abc.abstractmethod
    def start(self) -> None:
        ...

    @abc.abstractmethod
    def stop(self) -> None:
        ...

    @abc.abstractmethod
    def load_skill(self, name_or_id: str) -> Any:  # Skill
        ...

    @abc.abstractmethod
    def unload_skill(self, name_or_id: str, *, force: bool = False) -> bool:
        ...

    @abc.abstractmethod
    def execute_skill(
        self, name_or_id: str, input_data: Any, context: dict[str, Any] | None = None
    ) -> Any:  # SkillExecutionResult
        ...

    @abc.abstractmethod
    def get_skill(self, name_or_id: str) -> Any | None:  # Skill
        ...

    @abc.abstractmethod
    def list_loaded(self) -> list[Any]:  # list[Skill]
        ...

    @abc.abstractmethod
    def list_available(self) -> list[SkillManifest]:
        ...

    @abc.abstractmethod
    def install_skill(self, source_path: str, *, overwrite: bool = False) -> SkillManifest:
        ...

    @abc.abstractmethod
    def uninstall_skill(self, name_or_id: str) -> bool:
        ...


# Re-export for convenience (actual definitions in skills.skill)
class SkillManifest:  # type: ignore[no-redef]
    """Type alias - actual implementation in elara.skills.skill.SkillManifest"""
    pass


class SkillState:  # type: ignore[no-redef]
    """Type alias - actual implementation in elara.skills.skill.SkillState"""
    pass