"""Skills Engine — procedural memory for ELARA.

Provides skill discovery, loading, sandboxed execution, dependency resolution,
and versioning. Skills are self-contained units of capability defined by
a SKILL.md manifest and optional Python module.

Example SKILL.md:
---
name: my_skill
version: 1.0.0
description: Does something useful
dependencies: [other_skill]
---
# My Skill

Markdown documentation...

Example skill.py:
```python
def execute(input_data, context):
    return {"result": "done"}

def on_load(skill):
    pass

def on_unload(skill):
    pass
```
"""

from __future__ import annotations

from elara.skills.engine import (
    SkillsEngine,
    SkillsEngineConfig,
    get_skills_engine,
    set_skills_engine,
)
from elara.skills.executor import (
    SkillExecutor,
    SkillExecutionResult,
    create_skill_template,
    write_skill_template,
)
from elara.skills.parser import SkillParseError, parse_skill_file, write_skill_file
from elara.skills.registry import (
    SkillDependencyError,
    SkillRegistry,
    get_skill_registry,
    set_skill_registry,
)
from elara.skills.sandbox import SandboxLimits, SkillSandbox, SkillSandboxedExecutor
from elara.skills.skill import Skill, SkillManifest, SkillState

__all__ = [
    # Engine
    "SkillsEngine",
    "SkillsEngineConfig",
    "get_skills_engine",
    "set_skills_engine",
    # Registry
    "SkillRegistry",
    "SkillDependencyError",
    "get_skill_registry",
    "set_skill_registry",
    # Skill model
    "Skill",
    "SkillManifest",
    "SkillState",
    # Parser
    "SkillParseError",
    "parse_skill_file",
    "write_skill_file",
    # Sandbox
    "SandboxLimits",
    "SkillSandbox",
    "SkillSandboxedExecutor",
    # Executor
    "SkillExecutor",
    "SkillExecutionResult",
    "create_skill_template",
    "write_skill_template",
]