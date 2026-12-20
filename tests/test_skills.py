"""Tests for Skills Engine (Phase 6)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

from elara.skills.engine import SkillsEngine, SkillsEngineConfig
from elara.skills.executor import SkillExecutor, SkillExecutionResult
from elara.skills.parser import SkillParseError, parse_skill_file, write_skill_file
from elara.skills.registry import SkillDependencyError, SkillRegistry, get_skill_registry, set_skill_registry
from elara.skills.sandbox import SandboxLimits, SkillSandbox, SkillSandboxedExecutor
from elara.skills.skill import Skill, SkillManifest, SkillState
from elara.tools.skills import (
    SkillManageTool,
    SkillViewTool,
    SkillsListTool,
)


# -------------------------------------------------------------------------
# Fixtures
# -------------------------------------------------------------------------

@pytest.fixture
def temp_skills_dir():
    with tempfile.TemporaryDirectory() as tmp:
        yield Path(tmp)


@pytest.fixture
def registry(temp_skills_dir):
    reg = SkillRegistry(skills_dir=temp_skills_dir / "skills", builtin_skills_dir=temp_skills_dir / "builtin")
    set_skill_registry(reg)
    return reg


@pytest.fixture
def engine(temp_skills_dir, registry):
    from elara.skills.engine import set_skills_engine
    engine = SkillsEngine(
        config=SkillsEngineConfig(
            skills_dir=temp_skills_dir / "skills",
            builtin_skills_dir=temp_skills_dir / "builtin",
        ),
        registry=registry,
    )
    set_skills_engine(engine)
    return engine


# -------------------------------------------------------------------------
# Skill Manifest / Parser Tests
# -------------------------------------------------------------------------

class TestSkillManifest:
    def test_manifest_creation(self):
        manifest = SkillManifest(name="test_skill", version="1.0.0", description="Test skill")
        assert manifest.name == "test_skill"
        assert manifest.version == "1.0.0"
        assert manifest.description == "Test skill"
        assert manifest.unique_id == "test_skill@1.0.0"

    def test_manifest_defaults(self):
        manifest = SkillManifest(name="minimal")
        assert manifest.version == "0.1.0"
        assert manifest.license == "MIT"
        assert manifest.category == "general"
        assert manifest.dependencies == []
        assert manifest.provides == []
        assert manifest.tags == []


class TestSkillParser:
    def test_parse_with_frontmatter(self, temp_skills_dir):
        skill_dir = temp_skills_dir / "test_skill"
        skill_dir.mkdir()
        skill_file = skill_dir / "SKILL.md"
        skill_file.write_text(
            """---
name: my_skill
version: 1.2.0
description: A test skill
author: Test Author
license: Apache-2.0
category: testing
dependencies: [dep1, dep2]
tags: [test, demo]
---

# My Skill

This is the skill body.
""",
            encoding="utf-8",
        )

        manifest = parse_skill_file(skill_file)
        assert manifest.name == "my_skill"
        assert manifest.version == "1.2.0"
        assert manifest.description == "A test skill"
        assert manifest.author == "Test Author"
        assert manifest.license == "Apache-2.0"
        assert manifest.category == "testing"
        assert manifest.dependencies == ["dep1", "dep2"]
        assert manifest.tags == ["test", "demo"]
        assert "This is the skill body" in manifest.body

    def test_parse_without_frontmatter(self, temp_skills_dir):
        skill_dir = temp_skills_dir / "test_skill"
        skill_dir.mkdir()
        skill_file = skill_dir / "SKILL.md"
        skill_file.write_text("# Just a body\n\nNo frontmatter.", encoding="utf-8")

        manifest = parse_skill_file(skill_file)
        assert manifest.name == "test_skill"  # derived from filename
        assert manifest.version == "0.1.0"
        assert "Just a body" in manifest.body

    def test_parse_invalid_yaml(self, temp_skills_dir):
        skill_dir = temp_skills_dir / "test_skill"
        skill_dir.mkdir()
        skill_file = skill_dir / "SKILL.md"
        skill_file.write_text("---\nname: [invalid yaml\n---\nbody", encoding="utf-8")

        with pytest.raises(SkillParseError):
            parse_skill_file(skill_file)

    def test_write_and_roundtrip(self, temp_skills_dir):
        manifest = SkillManifest(
            name="roundtrip_skill",
            version="2.0.0",
            description="Roundtrip test",
            author="Tester",
            dependencies=["base"],
            tags=["test"],
            body="Skill content",
        )

        skill_dir = temp_skills_dir / "roundtrip_skill"
        skill_dir.mkdir()
        skill_file = skill_dir / "SKILL.md"

        write_skill_file(skill_file, manifest)
        parsed = parse_skill_file(skill_file)

        assert parsed.name == manifest.name
        assert parsed.version == manifest.version
        assert parsed.description == manifest.description
        assert parsed.author == manifest.author
        assert parsed.dependencies == manifest.dependencies
        assert parsed.tags == manifest.tags
        assert parsed.body == manifest.body


# -------------------------------------------------------------------------
# Skill Registry Tests
# -------------------------------------------------------------------------

class TestSkillRegistry:
    def test_discover_empty(self, registry):
        manifests = registry.discover()
        assert len(manifests) == 0

    def test_discover_skills(self, registry, temp_skills_dir):
        # Create a skill
        skill_dir = temp_skills_dir / "skills" / "test_skill"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            """---
name: test_skill
version: 1.0.0
description: Test
---
# Test
""",
            encoding="utf-8",
        )

        manifests = registry.discover()
        assert len(manifests) == 1
        assert manifests[0].name == "test_skill"

    def test_load_skill(self, registry, temp_skills_dir):
        skill_dir = temp_skills_dir / "skills" / "loadable"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            """---
name: loadable
version: 1.0.0
description: Loadable skill
---
# Loadable
""",
            encoding="utf-8",
        )
        # Create skill.py
        (skill_dir / "skill.py").write_text(
            """
def execute(input_data, context):
    return {"result": "done"}
""",
            encoding="utf-8",
        )

        skill = registry.load("loadable")
        assert skill.is_loaded
        assert skill.name == "loadable"
        assert skill.version == "1.0.0"

    def test_load_nonexistent_skill(self, registry):
        with pytest.raises(KeyError):
            registry.load("nonexistent")

    def test_unload_skill(self, registry, temp_skills_dir):
        skill_dir = temp_skills_dir / "skills" / "unloadable"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            """---
name: unloadable
version: 1.0.0
description: Unloadable skill
---
# Unloadable
""",
            encoding="utf-8",
        )

        registry.load("unloadable")
        assert registry.get("unloadable").is_loaded

        success = registry.unload("unloadable")
        assert success
        assert not registry.get("unloadable").is_loaded

    def test_install_skill(self, registry, temp_skills_dir):
        # Create source skill
        source_dir = temp_skills_dir / "source" / "installable"
        source_dir.mkdir(parents=True)
        (source_dir / "SKILL.md").write_text(
            """---
name: installable
version: 1.0.0
description: Installable skill
---
# Installable
""",
            encoding="utf-8",
        )

        manifest = registry.install(source_dir)
        assert manifest.name == "installable"

        # Verify installed
        installed = (temp_skills_dir / "skills" / "installable" / "SKILL.md")
        assert installed.exists()

    def test_uninstall_skill(self, registry, temp_skills_dir):
        # Create and install
        source_dir = temp_skills_dir / "source" / "uninstallable"
        source_dir.mkdir(parents=True)
        (source_dir / "SKILL.md").write_text(
            """---
name: uninstallable
version: 1.0.0
description: Uninstallable skill
---
# Uninstallable
""",
            encoding="utf-8",
        )

        registry.install(source_dir)
        success = registry.uninstall("uninstallable")
        assert success
        assert not (temp_skills_dir / "skills" / "uninstallable").exists()


# -------------------------------------------------------------------------
# Skills Engine Tests
# -------------------------------------------------------------------------

class TestSkillsEngine:
    def test_start_stop(self, engine):
        engine.start()
        engine.stop()

    def test_load_and_execute(self, engine, temp_skills_dir):
        # Create a skill with execute function
        skill_dir = temp_skills_dir / "skills" / "executable"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            """---
name: executable
version: 1.0.0
description: Executable skill
---
# Executable
""",
            encoding="utf-8",
        )
        (skill_dir / "skill.py").write_text(
            """
def execute(input_data, context):
    return {"input": input_data, "result": "processed"}

def on_load(skill):
    pass

def on_unload(skill):
    pass
""",
            encoding="utf-8",
        )

        engine.start()
        skill = engine.load_skill("executable")
        assert skill.is_loaded

        result = engine.execute_skill("executable", {"test": "data"})
        assert result.success
        assert result.output["input"] == {"test": "data"}

    def test_list_loaded(self, engine, temp_skills_dir):
        skill_dir = temp_skills_dir / "skills" / "listable"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            """---
name: listable
version: 1.0.0
description: Listable skill
---
# Listable
""",
            encoding="utf-8",
        )

        engine.load_skill("listable")
        loaded = engine.list_loaded()
        assert len(loaded) == 1
        assert loaded[0].name == "listable"


# -------------------------------------------------------------------------
# Sandbox Tests
# -------------------------------------------------------------------------

class TestSandbox:
    def test_sandbox_limits(self):
        limits = SandboxLimits(
            max_memory_mb=64,
            max_cpu_seconds=10,
            max_wall_seconds=30,
        )
        assert limits.max_memory_mb == 64
        assert limits.max_cpu_seconds == 10

    def test_sandbox_executor(self):
        executor = SkillSandboxedExecutor()

        def simple_func():
            return 42

        result = executor.execute_skill_function(simple_func)
        assert result == 42

    def test_sandbox_does_not_change_host_process_resource_limits(self):
        import importlib.util
        if importlib.util.find_spec("resource") is None:
            pytest.skip("POSIX resource limits are unavailable on this platform")
        import resource

        before = {
            name: resource.getrlimit(getattr(resource, name))
            for name in ("RLIMIT_AS", "RLIMIT_CPU", "RLIMIT_FSIZE")
            if hasattr(resource, name)
        }
        SkillSandboxedExecutor().execute_skill_function(lambda: "safe")
        after = {
            name: resource.getrlimit(getattr(resource, name))
            for name in before
        }
        assert after == before

    def test_sandbox_timeout(self):
        import time

        executor = SkillSandboxedExecutor(SandboxLimits(max_wall_seconds=2))

        def slow_func():
            time.sleep(5)
            return "done"

        with pytest.raises(Exception):  # SandboxError or Timeout
            executor.execute_skill_function(slow_func, timeout=1)


# -------------------------------------------------------------------------
# Tool Tests
# -------------------------------------------------------------------------

class TestSkillsTools:
    def test_skills_list_tool(self, engine, temp_skills_dir):
        # Create a skill
        skill_dir = temp_skills_dir / "skills" / "tool_test"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            """---
name: tool_test
version: 1.0.0
description: Tool test skill
---
# Tool Test
""",
            encoding="utf-8",
        )

        engine.load_skill("tool_test")

        tool = SkillsListTool()
        result = tool.execute(loaded_only=True)
        assert result.success
        data = json.loads(result.output)
        assert any(s["name"] == "tool_test" for s in data)

    def test_skill_view_tool(self, engine, temp_skills_dir):
        skill_dir = temp_skills_dir / "skills" / "view_test"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            """---
name: view_test
version: 2.0.0
description: View test skill
author: Tester
---
# View Test
""",
            encoding="utf-8",
        )

        engine.load_skill("view_test")

        tool = SkillViewTool()
        result = tool.execute(skill_id="view_test")
        assert result.success
        data = json.loads(result.output)
        assert data["name"] == "view_test"
        assert data["version"] == "2.0.0"
        assert data["author"] == "Tester"

    def test_skill_manage_tool_load_unload(self, engine, temp_skills_dir):
        skill_dir = temp_skills_dir / "skills" / "manage_test"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            """---
name: manage_test
version: 1.0.0
description: Manage test skill
---
# Manage Test
""",
            encoding="utf-8",
        )

        tool = SkillManageTool()

        # Load
        result = tool.execute(action="load", skill_id="manage_test")
        assert result.success

        # Unload
        result = tool.execute(action="unload", skill_id="manage_test")
        assert result.success


# -------------------------------------------------------------------------
# Skill State Tests
# -------------------------------------------------------------------------

class TestSkillState:
    def test_state_transitions(self):
        skill = Skill(manifest=SkillManifest(name="state_test"))

        assert skill.state == SkillState.UNLOADED
        assert not skill.is_loaded

        skill.mark_loading()
        assert skill.state == SkillState.LOADING

        skill.mark_loaded()
        assert skill.state == SkillState.LOADED
        assert skill.is_loaded
        assert skill.loaded_at is not None

        skill.mark_unloaded()
        assert skill.state == SkillState.UNLOADED
        assert not skill.is_loaded
        assert skill.loaded_at is None

    def test_error_state(self):
        skill = Skill(manifest=SkillManifest(name="error_test"))
        skill.mark_error("Test error")

        assert skill.state == SkillState.ERROR
        assert skill.error == "Test error"