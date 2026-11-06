"""Skill data models and state management."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


class SkillState(Enum):
    """Lifecycle state of a skill."""

    UNLOADED = "unloaded"
    LOADING = "loading"
    LOADED = "loaded"
    UNLOADING = "unloading"
    ERROR = "error"


@dataclass(frozen=True, kw_only=True)
class SkillManifest:
    """Parsed SKILL.md frontmatter + body."""

    name: str
    version: str = "0.1.0"
    description: str = ""
    author: str = ""
    license: str = "MIT"
    category: str = "general"
    dependencies: list[str] = field(default_factory=list)
    min_elara_version: str = "0.1.0"
    provides: list[str] = field(default_factory=list)  # tool names, agent names, etc.
    tags: list[str] = field(default_factory=list)
    body: str = ""
    source_path: str = ""

    @property
    def unique_id(self) -> str:
        return f"{self.name}@{self.version}"


@dataclass
class Skill:
    """A loadable, executable skill unit."""

    manifest: SkillManifest
    state: SkillState = SkillState.UNLOADED
    loaded_at: datetime | None = None
    error: str | None = None
    _module: Any = field(default=None, repr=False, init=False)

    @property
    def name(self) -> str:
        return self.manifest.name

    @property
    def version(self) -> str:
        return self.manifest.version

    @property
    def unique_id(self) -> str:
        return self.manifest.unique_id

    @property
    def is_loaded(self) -> bool:
        return self.state == SkillState.LOADED

    def mark_loading(self) -> None:
        self.state = SkillState.LOADING
        self.error = None

    def mark_loaded(self, module: Any = None) -> None:
        self.state = SkillState.LOADED
        self.loaded_at = datetime.now(timezone.utc)
        self._module = module
        self.error = None

    def mark_unloaded(self) -> None:
        self.state = SkillState.UNLOADED
        self.loaded_at = None
        self._module = None
        self.error = None

    def mark_error(self, error: str) -> None:
        self.state = SkillState.ERROR
        self.error = error

    def get_module(self) -> Any:
        return self._module