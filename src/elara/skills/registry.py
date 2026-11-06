"""Skill registry — discovery, loading, unloading, dependency resolution, versioning."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.events import EventBus, DomainEvent, get_event_bus
from elara.skills.parser import SkillParseError, parse_skill_file, write_skill_file
from elara.skills.skill import Skill, SkillManifest, SkillState

logger = logging.getLogger("elara.skills.registry")


@dataclass(frozen=True)
class SkillDependencyError(Exception):
    """Raised when skill dependencies cannot be resolved."""

    skill_name: str
    missing: list[str]
    message: str

    def __str__(self) -> str:
        return self.message


class SkillRegistry:
    """Manages skill discovery, loading, and lifecycle.

    - Discovers skills from filesystem (user skills dir + builtin skills dir)
    - Loads skills respecting dependency order
    - Supports versioning and unloading
    - Emits domain events for skill lifecycle changes
    """

    def __init__(
        self,
        skills_dir: Path | str | None = None,
        builtin_skills_dir: Path | str | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self.skills_dir = Path(skills_dir) if skills_dir else Path.cwd() / "data" / "skills"
        self.builtin_skills_dir = (
            Path(builtin_skills_dir)
            if builtin_skills_dir
            else Path(__file__).parent.parent / "skills_builtin"
        )
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self.builtin_skills_dir.mkdir(parents=True, exist_ok=True)

        self._skills: dict[str, Skill] = {}  # key = unique_id (name@version)
        self._by_name: dict[str, str] = {}  # name -> unique_id (latest loaded version)
        self._event_bus = event_bus or get_event_bus()

    # ---------------------------------------------------------------------
    # Discovery
    # ---------------------------------------------------------------------

    def discover(self) -> list[SkillManifest]:
        """Scan skills directories and return all skill manifests."""
        manifests: list[SkillManifest] = []
        for root in (self.builtin_skills_dir, self.skills_dir):
            if not root.is_dir():
                continue
            for skill_dir in root.iterdir():
                if not skill_dir.is_dir():
                    continue
                skill_file = skill_dir / "SKILL.md"
                if skill_file.is_file():
                    try:
                        manifest = parse_skill_file(skill_file)
                        manifests.append(manifest)
                    except SkillParseError as exc:
                        logger.warning("Failed to parse skill at %s: %s", skill_file, exc)
        return manifests

    def discover_unloaded(self) -> list[SkillManifest]:
        """Return manifests for skills not currently in registry."""
        loaded_ids = set(self._skills.keys())
        return [m for m in self.discover() if m.unique_id not in loaded_ids]

    # ---------------------------------------------------------------------
    # Loading / Unloading
    # ---------------------------------------------------------------------

    def load(self, name_or_id: str, *, allow_downgrade: bool = False) -> Skill:
        """Load a skill by name or unique_id. Resolves and loads dependencies first."""
        manifest = self._find_manifest(name_or_id)
        if not manifest:
            raise KeyError(f"Skill not found: {name_or_id}")

        return self._load_manifest(manifest, allow_downgrade=allow_downgrade)

    def _find_manifest(self, name_or_id: str) -> SkillManifest | None:
        """Find manifest by name or unique_id across both directories."""
        for root in (self.builtin_skills_dir, self.skills_dir):
            for skill_dir in root.iterdir():
                if not skill_dir.is_dir():
                    continue
                skill_file = skill_dir / "SKILL.md"
                if skill_file.is_file():
                    try:
                        manifest = parse_skill_file(skill_file)
                        if manifest.name == name_or_id or manifest.unique_id == name_or_id:
                            return manifest
                    except SkillParseError:
                        continue
        return None

    def _load_manifest(
        self, manifest: SkillManifest, *, allow_downgrade: bool = False
    ) -> Skill:
        # Check if already loaded (same or newer version)
        existing_id = self._by_name.get(manifest.name)
        if existing_id:
            existing = self._skills[existing_id]
            if existing.version == manifest.version:
                if existing.is_loaded:
                    return existing
                # Same version but unloaded — reload
            elif not allow_downgrade:
                from packaging import version as pkg_version

                if pkg_version.parse(existing.version) >= pkg_version.parse(manifest.version):
                    # Already have newer/equal version loaded
                    return existing

        # Resolve and load dependencies first
        for dep_name in manifest.dependencies:
            if dep_name not in self._by_name:
                dep_manifest = self._find_manifest(dep_name)
                if not dep_manifest:
                    raise SkillDependencyError(
                        skill_name=manifest.name,
                        missing=[dep_name],
                        message=f"Missing dependency '{dep_name}' for skill '{manifest.name}'",
                    )
                self._load_manifest(dep_manifest)

        # Create or update skill entry
        skill = Skill(manifest=manifest)
        self._skills[manifest.unique_id] = skill
        self._by_name[manifest.name] = manifest.unique_id

        # Emit loading event
        skill.mark_loading()
        self._emit(
            DomainEvent(
                event_type="skill.loading",
                source="skills.registry",
                message=f"Loading skill {manifest.unique_id}",
                metadata={"skill": manifest.unique_id},
            )
        )

        try:
            # Load the skill module (placeholder — actual execution in executor)
            module = self._load_module(manifest)
            skill.mark_loaded(module)

            self._emit(
                DomainEvent(
                    event_type="skill.loaded",
                    source="skills.registry",
                    message=f"Loaded skill {manifest.unique_id}",
                    metadata={"skill": manifest.unique_id},
                )
            )
            logger.info("Loaded skill: %s", manifest.unique_id)
            return skill

        except Exception as exc:
            skill.mark_error(str(exc))
            self._emit(
                DomainEvent(
                    event_type="skill.error",
                    source="skills.registry",
                    message=f"Failed to load skill {manifest.unique_id}: {exc}",
                    severity="error",
                    metadata={"skill": manifest.unique_id, "error": str(exc)},
                )
            )
            raise

    def _load_module(self, manifest: SkillManifest) -> Any:
        """Load the skill's Python module if present.

        Looks for `skill.py` or `skill/` package in the skill directory.
        Returns the module or None if not found.
        """
        skill_dir = Path(manifest.source_path).parent
        skill_py = skill_dir / "skill.py"
        skill_pkg = skill_dir / "skill" / "__init__.py"

        if skill_py.is_file():
            import importlib.util

            spec = importlib.util.spec_from_file_location(
                f"elara_skill_{manifest.name}", skill_py
            )
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
        elif skill_pkg.is_file():
            import importlib.util

            pkg_dir = skill_dir / "skill"
            spec = importlib.util.spec_from_file_location(
                f"elara_skill_{manifest.name}", skill_pkg
            )
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module

        return None

    def unload(self, name_or_id: str, *, force: bool = False) -> bool:
        """Unload a skill. Returns True if unloaded, False if not loaded."""
        skill = self._get_skill(name_or_id)
        if not skill or not skill.is_loaded:
            return False

        # Check for dependents
        if not force:
            dependents = self._find_dependents(skill.manifest.name)
            if dependents:
                raise RuntimeError(
                    f"Cannot unload '{skill.name}': required by {', '.join(dependents)}. Use force=True to override."
                )

        skill.mark_unloaded()
        self._emit(
            DomainEvent(
                event_type="skill.unloaded",
                source="skills.registry",
                message=f"Unloaded skill {skill.unique_id}",
                metadata={"skill": skill.unique_id},
            )
        )
        logger.info("Unloaded skill: %s", skill.unique_id)
        return True

    def _find_dependents(self, skill_name: str) -> list[str]:
        """Find loaded skills that depend on the given skill."""
        dependents = []
        for loaded_skill in self._skills.values():
            if skill_name in loaded_skill.manifest.dependencies:
                dependents.append(loaded_skill.name)
        return dependents

    def reload(self, name_or_id: str) -> Skill:
        """Reload a skill (unload then load)."""
        skill = self._get_skill(name_or_id)
        if skill:
            self.unload(skill.name, force=True)
        return self.load(name_or_id)

    # ---------------------------------------------------------------------
    # Query
    # ---------------------------------------------------------------------

    def get(self, name_or_id: str) -> Skill | None:
        return self._get_skill(name_or_id)

    def _get_skill(self, name_or_id: str) -> Skill | None:
        # Try exact unique_id
        if name_or_id in self._skills:
            return self._skills[name_or_id]
        # Try by name
        if name_or_id in self._by_name:
            return self._skills[self._by_name[name_or_id]]
        return None

    def list_loaded(self) -> list[Skill]:
        return [s for s in self._skills.values() if s.is_loaded]

    def list_all(self) -> list[Skill]:
        return list(self._skills.values())

    def list_available(self) -> list[SkillManifest]:
        """All discoverable skills (loaded + unloaded)."""
        return self.discover()

    # ---------------------------------------------------------------------
    # Installation / Removal
    # ---------------------------------------------------------------------

    def install(self, source_path: Path | str, *, overwrite: bool = False) -> SkillManifest:
        """Install a skill from a directory or SKILL.md file into user skills dir."""
        source = Path(source_path)
        if source.is_file() and source.name == "SKILL.md":
            skill_dir = source.parent
        elif source.is_dir():
            skill_dir = source
            source = skill_dir / "SKILL.md"
        else:
            raise ValueError("Source must be a skill directory or SKILL.md file")

        manifest = parse_skill_file(source)
        target_dir = self.skills_dir / manifest.name

        if target_dir.exists():
            if not overwrite:
                raise FileExistsError(f"Skill already installed: {manifest.name}")
            shutil.rmtree(target_dir)

        target_dir.mkdir(parents=True, exist_ok=True)
        # Copy entire skill directory
        for item in skill_dir.iterdir():
            if item.is_file():
                shutil.copy2(item, target_dir / item.name)
            elif item.is_dir():
                shutil.copytree(item, target_dir / item.name)

        # Re-parse from installed location
        installed_manifest = parse_skill_file(target_dir / "SKILL.md")
        logger.info("Installed skill: %s", installed_manifest.unique_id)

        self._emit(
            DomainEvent(
                event_type="skill.installed",
                source="skills.registry",
                message=f"Installed skill {installed_manifest.unique_id}",
                metadata={"skill": installed_manifest.unique_id},
            )
        )
        return installed_manifest

    def uninstall(self, name_or_id: str) -> bool:
        """Uninstall a skill (remove from user skills dir). Only works for user-installed skills."""
        skill = self._get_skill(name_or_id)
        if not skill:
            # Skill may be installed but never loaded — look up the manifest
            manifest = self._find_manifest(name_or_id)
            if not manifest:
                return False
            skill = Skill(manifest=manifest)

        skill_dir = Path(skill.manifest.source_path).parent
        # Only allow uninstalling from user skills dir (not builtin)
        try:
            skill_dir.relative_to(self.skills_dir)
        except ValueError:
            raise PermissionError("Cannot uninstall built-in skills")

        if skill.is_loaded:
            self.unload(skill.name, force=True)

        shutil.rmtree(skill_dir, ignore_errors=True)
        self._skills.pop(skill.unique_id, None)
        self._by_name.pop(skill.name, None)

        self._emit(
            DomainEvent(
                event_type="skill.uninstalled",
                source="skills.registry",
                message=f"Uninstalled skill {skill.name}",
                metadata={"skill": skill.name},
            )
        )
        logger.info("Uninstalled skill: %s", skill.name)
        return True

    # ---------------------------------------------------------------------
    # Event emission
    # ---------------------------------------------------------------------

    def _emit(self, event: DomainEvent) -> None:
        try:
            self._event_bus.publish(event)
        except Exception:
            logger.exception("Failed to emit skill event")


# -------------------------------------------------------------------------
# Module-level convenience (mirrors get_event_bus pattern)
# -------------------------------------------------------------------------

_registry: SkillRegistry | None = None


def get_skill_registry() -> SkillRegistry:
    global _registry
    if _registry is None:
        _registry = SkillRegistry()
    return _registry


def set_skill_registry(registry: SkillRegistry | None) -> None:
    global _registry
    _registry = registry