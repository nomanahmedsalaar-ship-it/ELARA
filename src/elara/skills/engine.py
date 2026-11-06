"""SkillsEngine — top-level orchestration for the skills system."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from elara.events import EventBus, DomainEvent, get_event_bus
from elara.skills.executor import SkillExecutor, SkillExecutionResult
from elara.skills.registry import SkillRegistry, get_skill_registry
from elara.skills.skill import Skill, SkillState
from elara.skills.sandbox import SandboxLimits

logger = logging.getLogger("elara.skills.engine")


@dataclass(frozen=True)
class SkillsEngineConfig:
    """Configuration for SkillsEngine."""

    skills_dir: Path | str | None = None
    builtin_skills_dir: Path | str | None = None
    auto_load: bool = False  # If True, load all discovered skills on start
    sandbox_limits: SandboxLimits | None = None


class SkillsEngine:
    """Main entry point for the Skills system.

    Coordinates:
    - SkillRegistry: discovery, loading, lifecycle
    - SkillExecutor: sandboxed execution
    - EventBus integration: emits skill lifecycle events
    """

    def __init__(
        self,
        config: SkillsEngineConfig | None = None,
        registry: SkillRegistry | None = None,
        executor: SkillExecutor | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self.config = config or SkillsEngineConfig()
        self._event_bus = event_bus or get_event_bus()

        self.registry = registry or SkillRegistry(
            skills_dir=self.config.skills_dir,
            builtin_skills_dir=self.config.builtin_skills_dir,
            event_bus=self._event_bus,
        )

        self.executor = executor or SkillExecutor(
            sandbox_limits=self.config.sandbox_limits,
            event_bus=self._event_bus,
        )

        self._auto_loaded: bool = False

    def start(self) -> None:
        """Initialize the engine and optionally auto-load skills."""
        self._emit(
            DomainEvent(
                event_type="skills.engine.started",
                source="skills.engine",
                message="SkillsEngine started",
            )
        )

        if self.config.auto_load and not self._auto_loaded:
            self.load_all_discovered()
            self._auto_loaded = True

    def stop(self) -> None:
        """Shutdown: unload all skills."""
        for skill in self.registry.list_loaded():
            try:
                self.unload_skill(skill.name)
            except Exception:
                logger.exception("Failed to unload skill during shutdown: %s", skill.name)

        self._emit(
            DomainEvent(
                event_type="skills.engine.stopped",
                source="skills.engine",
                message="SkillsEngine stopped",
            )
        )

    # ---------------------------------------------------------------------
    # Skill lifecycle (delegates to registry + executor)
    # ---------------------------------------------------------------------

    def load_skill(self, name_or_id: str) -> Skill:
        """Load a skill and register its hooks."""
        skill = self.registry.load(name_or_id)
        self._register_skill_hooks(skill)
        self.executor.call_on_load(skill)
        return skill

    def unload_skill(self, name_or_id: str, *, force: bool = False) -> bool:
        """Unload a skill and call its on_unload hook."""
        skill = self.registry.get(name_or_id)
        if not skill or not skill.is_loaded:
            return False

        self.executor.call_on_unload(skill)
        return self.registry.unload(name_or_id, force=force)

    def reload_skill(self, name_or_id: str) -> Skill:
        """Reload a skill."""
        skill = self.registry.get(name_or_id)
        if skill and skill.is_loaded:
            self.executor.call_on_unload(skill)
        skill = self.registry.reload(name_or_id)
        self._register_skill_hooks(skill)
        self.executor.call_on_load(skill)
        return skill

    def execute_skill(
        self, name_or_id: str, input_data: Any, context: dict[str, Any] | None = None
    ) -> SkillExecutionResult:
        """Execute a loaded skill."""
        skill = self.registry.get(name_or_id)
        if not skill:
            return SkillExecutionResult(
                success=False,
                error=f"Skill not found: {name_or_id}",
                skill_name=name_or_id,
            )
        return self.executor.execute(skill, input_data, context)

    def load_all_discovered(self) -> list[Skill]:
        """Load all discoverable skills."""
        loaded = []
        for manifest in self.registry.discover_unloaded():
            try:
                skill = self.load_skill(manifest.unique_id)
                loaded.append(skill)
            except Exception:
                logger.exception("Failed to auto-load skill: %s", manifest.unique_id)
        return loaded

    # ---------------------------------------------------------------------
    # Query
    # ---------------------------------------------------------------------

    def get_skill(self, name_or_id: str) -> Skill | None:
        return self.registry.get(name_or_id)

    def list_loaded(self) -> list[Skill]:
        return self.registry.list_loaded()

    def list_all(self) -> list[Skill]:
        return self.registry.list_all()

    def list_available(self) -> list[Any]:
        """Return all discoverable skill manifests."""
        return self.registry.list_available()

    # ---------------------------------------------------------------------
    # Installation
    # ---------------------------------------------------------------------

    def install_skill(self, source_path: Path | str, *, overwrite: bool = False) -> Any:
        """Install a skill from a directory."""
        return self.registry.install(source_path, overwrite=overwrite)

    def uninstall_skill(self, name_or_id: str) -> bool:
        """Uninstall a user-installed skill."""
        return self.registry.uninstall(name_or_id)

    # ---------------------------------------------------------------------
    # Internal
    # ---------------------------------------------------------------------

    def _register_skill_hooks(self, skill: Skill) -> None:
        """Extract and register hook functions from a skill's module."""
        module = skill.get_module()
        if not module:
            return

        hooks = {}
        for hook_name in ("on_load", "on_unload", "execute", "on_event"):
            if hasattr(module, hook_name):
                hooks[hook_name] = getattr(module, hook_name)

        if hooks:
            self.executor.register_hooks(skill, hooks)

    def _emit(self, event: DomainEvent) -> None:
        try:
            self._event_bus.publish(event)
        except Exception:
            logger.exception("Failed to emit skills engine event")


# -------------------------------------------------------------------------
# Module-level convenience
# -------------------------------------------------------------------------

_engine: SkillsEngine | None = None


def get_skills_engine() -> SkillsEngine:
    global _engine
    if _engine is None:
        _engine = SkillsEngine()
    return _engine


def set_skills_engine(engine: SkillsEngine | None) -> None:
    global _engine
    _engine = engine