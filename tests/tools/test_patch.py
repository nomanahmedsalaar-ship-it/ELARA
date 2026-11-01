"""
Tests for PatchTool fuzzy find-and-replace.
"""
from __future__ import annotations

import pytest

from pathlib import Path

from elara.tools.patch import PatchTool


class TestPatchToolSchema:
    """Verify PatchTool schema."""

    def test_schema_name(self):
        tool = PatchTool()
        assert tool.schema.name == "patch"

    def test_schema_parameters(self):
        tool = PatchTool()
        parameters = {
            parameter.name: parameter
            for parameter in tool.schema.parameters
        }
        assert parameters["path"].required is True
        assert parameters["path"].type == "string"
        assert parameters["find"].required is True
        assert parameters["find"].type == "string"
        assert parameters["replace"].required is True
        assert parameters["replace"].type == "string"
        assert parameters["expected_replacements"].required is False
        assert parameters["expected_replacements"].type == "integer"
        assert parameters["strategy"].required is False
        assert parameters["strategy"].type == "string"


class TestPatchToolRejectsInvalidInput:
    """Verify input validation."""

    def test_rejects_empty_path(self, tmp_path: Path):
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(path="", find="a", replace="b")
        assert result.success is False
        assert result.error == "File path cannot be empty"

    def test_rejects_empty_find(self, tmp_path: Path):
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(path="x.txt", find="", replace="b")
        assert result.success is False
        assert result.error == "Find text cannot be empty"

    def test_rejects_path_outside_workspace(self, tmp_path: Path):
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(path="../outside.py", find="a", replace="b")
        assert result.success is False
        assert result.error == "File path is outside the ELARA workspace"

    def test_rejects_absolute_path_outside_workspace(self, tmp_path: Path):
        outside = tmp_path.parent / "outside.py"
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(path=str(outside), find="a", replace="b")
        assert result.success is False
        assert result.error == "File path is outside the ELARA workspace"

    def test_rejects_directory_path(self, tmp_path: Path):
        (tmp_path / "folder").mkdir()
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(path="folder", find="a", replace="b")
        assert result.success is False
        assert result.error == "Path is not a file: folder"

    def test_rejects_missing_file(self, tmp_path: Path):
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(path="missing.py", find="a", replace="b")
        assert result.success is False
        assert result.error == "File not found: missing.py"

    def test_rejects_unknown_strategy(self, tmp_path: Path):
        file_path = tmp_path / "x.txt"
        file_path.write_text("a\n", encoding="utf-8")
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(path="x.txt", find="a", replace="b", strategy="unknown")
        assert result.success is False
        assert result.error == "Unknown strategy: unknown"

    def test_rejects_negative_expected_replacements(self, tmp_path: Path):
        file_path = tmp_path / "x.txt"
        file_path.write_text("a\n", encoding="utf-8")
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(
            path="x.txt", find="a", replace="b", expected_replacements=-1
        )
        assert result.success is False
        assert result.error == "expected_replacements must be at least 1"


class TestPatchToolExactStrategy:
    """Verify exact-match strategy."""

    def test_exact_replacement_succeeds(self, tmp_path: Path):
        file_path = tmp_path / "example.py"
        file_path.write_text("value = 1\n", encoding="utf-8")
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(
            path="example.py",
            find="value = 1",
            replace="value = 2",
        )
        assert result.success is True
        assert "1 replacement" in result.output
        assert file_path.read_text(encoding="utf-8") == "value = 2\n"

    def test_exact_replacement_count_mismatch(self, tmp_path: Path):
        file_path = tmp_path / "example.py"
        file_path.write_text("value = 1\nvalue = 1\n", encoding="utf-8")
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(
            path="example.py",
            find="value = 1",
            replace="value = 2",
            expected_replacements=1,
        )
        assert result.success is False
        assert result.error is not None
        assert "Replacement count mismatch" in result.error
        assert file_path.read_text(encoding="utf-8") == "value = 1\nvalue = 1\n"

    def test_exact_replacement_not_found(self, tmp_path: Path):
        file_path = tmp_path / "example.py"
        file_path.write_text("value = 1\n", encoding="utf-8")
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(
            path="example.py",
            find="value = 99",
            replace="value = 2",
        )
        assert result.success is False
        assert result.error == "Find text was not found in file"
        assert file_path.read_text(encoding="utf-8") == "value = 1\n"

    def test_exact_replacement_respects_max_replacements(self, tmp_path: Path):
        file_path = tmp_path / "x.txt"
        file_path.write_text("x\nx\nx\n", encoding="utf-8")
        tool = PatchTool(workspace=tmp_path, max_replacements=2)
        result = tool.execute(path="x.txt", find="x", replace="y")
        assert result.success is False
        assert result.error is not None
        assert "exceeds maximum allowed" in result.error
        assert file_path.read_text(encoding="utf-8") == "x\nx\nx\n"


class TestPatchToolWhitespaceStrategy:
    """Verify whitespace-agnostic strategy."""

    def test_whitespace_replacement_succeeds(self, tmp_path: Path):
        file_path = tmp_path / "example.py"
        file_path.write_text("value  =  1\n", encoding="utf-8")
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(
            path="example.py",
            find="value = 1",
            replace="value = 2",
            strategy="whitespace",
        )
        assert result.success is True
        assert "1 replacement" in result.output
        assert file_path.read_text(encoding="utf-8") == "value = 2\n"

    def test_whitespace_strategy_not_found(self, tmp_path: Path):
        file_path = tmp_path / "example.py"
        file_path.write_text("value = 1\n", encoding="utf-8")
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(
            path="example.py",
            find="value = 99",
            replace="value = 2",
            strategy="whitespace",
        )
        assert result.success is False
        assert result.error == "Find text was not found in file"

    def test_whitespace_strategy_count_mismatch(self, tmp_path: Path):
        file_path = tmp_path / "example.py"
        file_path.write_text(
            "value = 1\nvalue  =  1\n",
            encoding="utf-8",
        )
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(
            path="example.py",
            find="value = 1",
            replace="value = 2",
            strategy="whitespace",
            expected_replacements=1,
        )
        assert result.success is False
        assert "Replacement count mismatch" in result.error

    def test_whitespace_strategy_multiple_replacements(self, tmp_path: Path):
        file_path = tmp_path / "example.py"
        file_path.write_text(
            "value = 1\nvalue  =  1\nvalue\t= 1\n",
            encoding="utf-8",
        )
        tool = PatchTool(workspace=tmp_path)
        result = tool.execute(
            path="example.py",
            find="value = 1",
            replace="value = 2",
            strategy="whitespace",
        )
        assert result.success is True
        assert "3 replacements" in result.output
        content = file_path.read_text(encoding="utf-8")
        assert content.count("value = 2") == 3


class TestPatchToolSafetyPolicy:
    """Verify PatchTool is treated as controlled write."""

    def test_patch_in_controlled_write_set(self):
        from elara.tools.safety_policy import ToolSafetyPolicy

        policy = ToolSafetyPolicy()
        assert "patch" in policy.CONTROLLED_WRITE_TOOLS

    def test_policy_requires_approval_for_patch(self, tmp_path: Path):
        from elara.tools.safety_policy import ToolSafetyPolicy

        policy = ToolSafetyPolicy()
        tool = PatchTool(workspace=tmp_path)
        allowed, error = policy.validate(
            tool,
            {"path": "x.txt", "find": "a", "replace": "b"},
        )
        assert allowed is False
        assert error == "patch requires explicit approval"


class TestPatchToolRegistration:
    """Verify PatchTool can be registered and resolved."""

    def test_registration(self):
        from elara.tools.registry import ToolRegistry

        registry = ToolRegistry()
        registry.register(PatchTool())
        registered = registry.get("patch")
        assert registered is not None
        assert registered.name == "patch"

    def test_importable_from_tools_package(self):
        from elara.tools import PatchTool as ImportedPatchTool

        assert ImportedPatchTool is PatchTool
