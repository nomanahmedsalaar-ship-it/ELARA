"""Skill executor — runs skill instructions and integrates with ELARA runtime."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from elara.events import DomainEvent, EventBus, get_event_bus
from elara.skills.sandbox import SkillSandboxedExecutor, SandboxLimits
from elara.skills.skill import Skill, SkillState

logger = logging.getLogger("elara.skills.executor")


@dataclass(frozen=True)
class SkillExecutionResult:
    """Result of a skill execution."""

    success: bool
    output: Any = None
    error: str | None = None
    skill_name: str = ""
    execution_time_ms: float = 0.0


class SkillExecutor:
    """Executes skill code within a sandboxed environment.

    Integrates with ELARA's event bus and provides standard entry points:
    - `on_load(skill)` — called when skill is loaded
    - `on_unload(skill)` — called when skill is unloaded
    - `execute(input)` — main skill execution
    """

    def __init__(
        self,
        sandbox_limits: SandboxLimits | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self.executor = SkillSandboxedExecutor(sandbox_limits)
        self._event_bus = event_bus or get_event_bus()
        self._skill_hooks: dict[str, dict[str, Callable]] = {}

    def register_hooks(self, skill: Skill, hooks: dict[str, Callable]) -> None:
        """Register hook functions for a skill.

        Expected hooks:
        - 'on_load': (skill) -> None
        - 'on_unload': (skill) -> None
        - 'execute': (input, context) -> Any
        - 'on_event': (event) -> None
        """
        self._skill_hooks[skill.unique_id] = hooks

    def run_hook(self, skill: Skill, hook_name: str, *args, **kwargs) -> Any:
        """Run a named hook for a skill."""
        hooks = self._skill_hooks.get(skill.unique_id)
        if not hooks or hook_name not in hooks:
            return None

        hook_func = hooks[hook_name]

        def wrapper():
            return hook_func(*args, **kwargs)

        try:
            return self.executor.execute_skill_function(wrapper)
        except Exception as exc:
            logger.exception("Hook %s for skill %s failed", hook_name, skill.name)
            raise

    def execute(
        self, skill: Skill, input_data: Any, context: dict[str, Any] | None = None
    ) -> SkillExecutionResult:
        """Execute a skill's main function."""
        import time

        start = time.perf_counter()

        if skill.state != SkillState.LOADED:
            return SkillExecutionResult(
                success=False,
                error=f"Skill not loaded: {skill.name}",
                skill_name=skill.name,
            )

        hooks = self._skill_hooks.get(skill.unique_id, {})
        execute_func = hooks.get("execute")

        if not execute_func:
            return SkillExecutionResult(
                success=False,
                error=f"Skill has no execute hook: {skill.name}",
                skill_name=skill.name,
            )

        def wrapper():
            return execute_func(input_data, context or {})

        try:
            output = self.executor.execute_skill_function(wrapper)
            elapsed = (time.perf_counter() - start) * 1000

            self._emit(
                DomainEvent(
                    event_type="skill.executed",
                    source="skills.executor",
                    message=f"Executed skill {skill.name}",
                    metadata={
                        "skill": skill.unique_id,
                        "success": True,
                        "execution_time_ms": elapsed,
                    },
                )
            )

            return SkillExecutionResult(
                success=True,
                output=output,
                skill_name=skill.name,
                execution_time_ms=elapsed,
            )

        except Exception as exc:
            elapsed = (time.perf_counter() - start) * 1000
            error_msg = str(exc)

            self._emit(
                DomainEvent(
                    event_type="skill.execution_failed",
                    source="skills.executor",
                    message=f"Skill execution failed: {skill.name}: {error_msg}",
                    severity="error",
                    metadata={
                        "skill": skill.unique_id,
                        "success": False,
                        "error": error_msg,
                        "execution_time_ms": elapsed,
                    },
                )
            )

            return SkillExecutionResult(
                success=False,
                error=error_msg,
                skill_name=skill.name,
                execution_time_ms=elapsed,
            )

    def call_on_load(self, skill: Skill) -> None:
        """Call the on_load hook for a skill."""
        self.run_hook(skill, "on_load", skill)

    def call_on_unload(self, skill: Skill) -> None:
        """Call the on_unload hook for a skill."""
        self.run_hook(skill, "on_unload", skill)

    def _emit(self, event: DomainEvent) -> None:
        try:
            self._event_bus.publish(event)
        except Exception:
            logger.exception("Failed to emit skill execution event")


# -------------------------------------------------------------------------
# Default skill template helpers
# -------------------------------------------------------------------------

DEFAULT_SKILL_TEMPLATE = """---
name: {name}
version: 0.1.0
description: {description}
author: {author}
license: MIT
category: general
dependencies: []
min_elara_version: 0.1.0
provides: []
tags: []
---

# {name}

{description}

## Usage

This skill provides ...

## API

```python
# Skill entry point
def execute(input_data, context):
    \"\"\"Main execution function.\"\"\"
    return {{"result": "done"}}

def on_load(skill):
    \"\"\"Called when skill is loaded.\"\"\"
    pass

def on_unload(skill):
    \"\"\"Called when skill is unloaded.\"\"\"
    pass
```

"""


def create_skill_template(name: str, description: str = "", author: str = "") -> str:
    """Generate a starter SKILL.md template."""
    return DEFAULT_SKILL_TEMPLATE.format(
        name=name, description=description, author=author
    )


def write_skill_template(
    path: Path | str, name: str, description: str = "", author: str = ""
) -> None:
    """Write a starter skill template to a directory."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    skill_file = path / "SKILL.md"
    skill_file.write_text(create_skill_template(name, description, author), encoding="utf-8")

    # Create skill.py stub
    skill_py = path / "skill.py"
    if not skill_py.exists():
        skill_py.write_text(
            f'"""Skill: {name}"""\n\n'
            f'def execute(input_data, context):\n'
            f'    """Main execution function."""\n'
            f'    return {{"result": "done", "input": input_data}}\n\n'
            f'def on_load(skill):\n'
            f'    """Called when skill is loaded."""\n'
            f'    pass\n\n'
            f'def on_unload(skill):\n'
            f'    """Called when skill is unloaded."""\n'
            f'    pass\n',
            encoding="utf-8",
        )