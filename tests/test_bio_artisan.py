"""Tests for the ARTISAN bio-cell (coding/engineering)."""
from __future__ import annotations

import tempfile
import sys
from pathlib import Path

import pytest

from elara.bio.artisan import (
    ArtisanCell,
    CodeOrganelle,
    CodeOrganelleState,
    TDDCycle,
    TDDPhase,
)


# =========================================================================
# CodeOrganelle tests
# =========================================================================

class TestCodeOrganelle:
    """Tests for the CodeOrganelle."""
    
    def test_code_organelle_creation(self):
        """Test code organelle initializes correctly."""
        organelle = CodeOrganelle(
            id="code_1",
            name="test_code",
        )
        assert organelle.kind == "code"
        assert organelle.state is CodeOrganelleState.IDLE
        assert organelle.current_file is None
        assert organelle.file_history == {}
    
    def test_code_organelle_utilization_idle(self):
        """Test utilization is 0 when idle."""
        organelle = CodeOrganelle(id="code_1")
        assert organelle.utilization() == 0.0
    
    def test_code_organelle_utilization_active(self):
        """Test utilization increases with workload."""
        organelle = CodeOrganelle(id="code_1", capacity=10.0, workload=5.0)
        assert organelle.utilization() == pytest.approx(0.5)
    
    def test_read_file_success(self, tmp_path: Path):
        """Test reading a file successfully."""
        test_file = tmp_path / "test.py"
        test_file.write_text("print('hello')")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.read_file("test.py")
        
        assert result["status"] == "success"
        assert result["content"] == "print('hello')"
        assert result["path"] == "test.py"
        assert organelle.current_file == "test.py"
    
    def test_read_file_not_found(self, tmp_path: Path):
        """Test reading a non-existent file."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.read_file("nonexistent.py")
        
        assert result["status"] == "error"
        assert "not found" in result["error"].lower()
    
    def test_read_file_invalid_path(self, tmp_path: Path):
        """Test reading with invalid path."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.read_file("../../outside.py")
        
        assert result["status"] == "error"
    
    def test_write_file_creates_new(self, tmp_path: Path):
        """Test writing a new file."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.write_file("new.py", "print('new')")
        
        assert result["status"] == "success"
        assert result["path"] == "new.py"
        
        written = tmp_path / "new.py"
        assert written.exists()
        assert written.read_text() == "print('new')"
    
    def test_write_file_overwrites(self, tmp_path: Path):
        """Test overwriting an existing file."""
        existing = tmp_path / "existing.py"
        existing.write_text("old content")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.write_file("existing.py", "new content")
        
        assert result["status"] == "success"
        assert existing.read_text() == "new content"
        # Check history was saved
        assert "existing.py" in organelle.file_history
        assert organelle.file_history["existing.py"][0] == "old content"
    
    def test_write_file_creates_directories(self, tmp_path: Path):
        """Test that write_file creates parent directories."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.write_file("sub/dir/file.py", "content")
        
        assert result["status"] == "success"
        assert (tmp_path / "sub" / "dir" / "file.py").exists()
    
    def test_patch_success(self, tmp_path: Path):
        """Test successful patch operation."""
        test_file = tmp_path / "patch.py"
        test_file.write_text("def old_name(): pass")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.patch("patch.py", "old_name", "new_name")
        
        assert result["status"] == "success"
        assert result["replacements"] == 1
        assert test_file.read_text() == "def new_name(): pass"
    
    def test_patch_not_found(self, tmp_path: Path):
        """Test patch when pattern not found."""
        test_file = tmp_path / "nopatch.py"
        test_file.write_text("def foo(): pass")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.patch("nopatch.py", "nonexistent", "replacement")
        
        assert result["status"] == "error"
        assert "not found" in result["error"].lower()
    
    def test_patch_empty_old_string(self, tmp_path: Path):
        """Test patch with empty old_string."""
        test_file = tmp_path / "empty.py"
        test_file.write_text("content")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.patch("empty.py", "", "replacement")
        
        assert result["status"] == "error"
        assert "empty" in result["error"].lower()
    
    def test_patch_expected_replacements_mismatch(self, tmp_path: Path):
        """Test patch when expected count doesn't match."""
        test_file = tmp_path / "multi.py"
        test_file.write_text("foo bar foo")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.patch("multi.py", "foo", "baz", expected_replacements=1)
        
        assert result["status"] == "error"
        assert "expected" in result["error"].lower()
    
    def test_search_files_by_name(self, tmp_path: Path):
        """Test searching files by name."""
        (tmp_path / "test_foo.py").write_text("content1")
        (tmp_path / "test_bar.py").write_text("content2")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.search_files("foo", filename_only=True)
        
        assert result["status"] == "success"
        assert result["count"] >= 1
        paths = [r["path"] for r in result["results"]]
        assert any("test_foo.py" in p for p in paths)
    
    def test_search_files_by_content(self, tmp_path: Path):
        """Test searching files by content."""
        (tmp_path / "a.py").write_text("unique_content_xyz")
        (tmp_path / "b.py").write_text("other content")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.search_files("unique_content_xyz")
        
        assert result["status"] == "success"
        paths = [r["path"] for r in result["results"]]
        assert any("a.py" in p for p in paths)
    
    def test_search_files_empty_query(self, tmp_path: Path):
        """Test search with empty query."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.search_files("")
        
        assert result["status"] == "error"
    
    def test_terminal_success(self, tmp_path: Path):
        """Test terminal command execution."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.terminal("echo hello")
        
        assert result["status"] == "success"
        assert "hello" in result.get("stdout", "").lower()
    
    def test_terminal_empty_command(self, tmp_path: Path):
        """Test terminal with empty command."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.terminal("   ")
        
        assert result["status"] == "error"
        assert "empty" in result["error"].lower()
    
    def test_terminal_timeout(self, tmp_path: Path):
        """Test terminal command timeout."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        # Use the active interpreter so the timeout test is independent of shell tools.
        command = f'"{sys.executable}" -c "import time; time.sleep(10)"'
        result = organelle.terminal(command, timeout=1)
        
        assert result["status"] == "error"
        assert "timed out" in result.get("error", "").lower()
    
    def test_process_message_routes_correctly(self, tmp_path: Path):
        """Test that process_message routes to correct operations."""
        test_file = tmp_path / "msg.py"
        test_file.write_text("original")
        
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        
        # Test read_file routing
        result = organelle.process({"action": "read_file", "path": "msg.py"})
        assert result["status"] == "success"
        assert "original" in result["content"]
        
        # Test write_file routing
        result = organelle.process({"action": "write_file", "path": "new.py", "content": "new"})
        assert result["status"] == "success"
        
        # Test search_files routing
        result = organelle.process({"action": "search_files", "query": "msg"})
        assert result["status"] == "success"
        
        # Test terminal routing
        result = organelle.process({"action": "terminal", "command": "echo test"})
        assert result["status"] == "success"
    
    def test_process_unknown_action(self, tmp_path: Path):
        """Test process with unknown action."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.process({"action": "unknown_action"})
        
        assert result["status"] == "unknown_action"
    
    def test_process_set_state(self, tmp_path: Path):
        """Test setting organelle state."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.process({"action": "set_state", "state": "implementing"})
        
        assert result["status"] == "state_changed"
        assert organelle.state is CodeOrganelleState.IMPLEMENTING
    
    def test_process_invalid_state(self, tmp_path: Path):
        """Test setting invalid state."""
        organelle = CodeOrganelle(id="code_1", workspace=tmp_path)
        result = organelle.process({"action": "set_state", "state": "invalid"})
        
        assert result["status"] == "error"


# =========================================================================
# TDDCycle tests
# =========================================================================

class TestTDDCycle:
    """Tests for TDDCycle."""
    
    def test_cycle_creation(self):
        """Test TDD cycle initializes correctly."""
        cycle = TDDCycle(goal="Test feature")
        assert cycle.phase is TDDPhase.RED
        assert cycle.goal == "Test feature"
        assert cycle.iterations == 0
        assert not cycle.passed
    
    def test_cycle_advance_red_to_green(self):
        """Test advancing from RED to GREEN."""
        cycle = TDDCycle()
        assert cycle.phase is TDDPhase.RED
        
        new_phase = cycle.advance()
        assert new_phase is TDDPhase.GREEN
        assert cycle.phase is TDDPhase.GREEN
    
    def test_cycle_advance_green_to_refactor(self):
        """Test advancing from GREEN to REFACTOR."""
        cycle = TDDCycle()
        cycle.advance()  # RED -> GREEN
        new_phase = cycle.advance()
        
        assert new_phase is TDDPhase.REFACTOR
        assert cycle.phase is TDDPhase.REFACTOR
    
    def test_cycle_advance_refactor_to_red(self):
        """Test advancing from REFACTOR back to RED (new iteration)."""
        cycle = TDDCycle()
        cycle.advance()  # RED -> GREEN
        cycle.advance()  # GREEN -> REFACTOR
        new_phase = cycle.advance()
        
        assert new_phase is TDDPhase.RED
        assert cycle.phase is TDDPhase.RED
        assert cycle.iterations == 1
    
    def test_cycle_record_error(self):
        """Test recording errors."""
        cycle = TDDCycle()
        cycle.record_error("Test failed")
        
        assert len(cycle.errors) == 1
        assert cycle.errors[0] == "Test failed"
    
    def test_cycle_clear_errors(self):
        """Test clearing errors."""
        cycle = TDDCycle()
        cycle.record_error("Error 1")
        cycle.record_error("Error 2")
        cycle.clear_errors()
        
        assert len(cycle.errors) == 0


# =========================================================================
# ArtisanCell tests
# =========================================================================

class TestArtisanCell:
    """Tests for the ArtisanCell."""
    
    def test_artisan_cell_creation(self, tmp_path: Path):
        """Test ArtisanCell initializes correctly."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        assert cell.kind == "artisan"
        assert cell.workspace == tmp_path
        assert cell.code is not None
        assert cell.code.kind == "code"
        assert cell.language == "python"
    
    def test_artisan_cell_activates(self, tmp_path: Path):
        """Test ArtisanCell can activate."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        cell.activate()
        
        assert cell.state.name == "ACTIVE"
    
    def test_artisan_cell_has_code_organelle(self, tmp_path: Path):
        """Test ArtisanCell has code organelle."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        assert cell.code is not None
        organelles = cell.list_organelles()
        assert len(organelles) == 1
        assert organelles[0].kind == "code"
    
    def test_set_workspace(self, tmp_path: Path):
        """Test setting workspace path."""
        cell = ArtisanCell(id="artisan_1")
        cell.set_workspace(tmp_path)
        
        assert cell.workspace == tmp_path
        assert cell.code.workspace == tmp_path
    
    # ==================== Code Operations ====================
    
    def test_read_code(self, tmp_path: Path):
        """Test reading code through ArtisanCell."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        test_file = tmp_path / "read_test.py"
        test_file.write_text("x = 42")
        
        result = cell.read_code("read_test.py")
        
        assert result["status"] == "success"
        assert "42" in result["content"]
    
    def test_write_code(self, tmp_path: Path):
        """Test writing code through ArtisanCell."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        result = cell.write_code("write_test.py", "y = 100")
        
        assert result["status"] == "success"
        assert (tmp_path / "write_test.py").exists()
    
    def test_patch_code(self, tmp_path: Path):
        """Test patching code through ArtisanCell."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        test_file = tmp_path / "patch_test.py"
        test_file.write_text("old_var = 1")
        
        result = cell.patch_code("patch_test.py", "old_var", "new_var")
        
        assert result["status"] == "success"
        assert test_file.read_text() == "new_var = 1"
    
    def test_search_codebase(self, tmp_path: Path):
        """Test searching codebase through ArtisanCell."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        (tmp_path / "search_test.py").write_text("def search_target(): pass")
        
        result = cell.search_codebase("search_target")
        
        assert result["status"] == "success"
        assert result["count"] >= 1
    
    def test_run_command(self, tmp_path: Path):
        """Test running commands through ArtisanCell."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        result = cell.run_command("echo command_test")
        
        assert result["status"] == "success"
        assert "command_test" in result.get("stdout", "")
    
    # ==================== Validation ====================
    
    def test_validate_python_syntax_valid(self, tmp_path: Path):
        """Test validating valid Python syntax."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        result = cell.validate_python_syntax("def foo(): return 42")
        
        assert result["valid"] is True
        assert result["errors"] == []
    
    def test_validate_python_syntax_invalid(self, tmp_path: Path):
        """Test validating invalid Python syntax."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        result = cell.validate_python_syntax("def foo(:")
        
        assert result["valid"] is False
        assert len(result["errors"]) > 0
    
    def test_validate_file_syntax(self, tmp_path: Path):
        """Test validating a file's syntax."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        test_file = tmp_path / "syntax_test.py"
        test_file.write_text("valid = True")
        
        result = cell.validate_file_syntax("syntax_test.py")
        
        assert result["valid"] is True
    
    # ==================== TDD Workflow ====================
    
    def test_start_tdd_cycle(self, tmp_path: Path):
        """Test starting a TDD cycle."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        cycle = cell.start_tdd_cycle("Implement add function")
        
        assert cycle.goal == "Implement add function"
        assert cell.current_cycle is cycle
        assert len(cell.tdd_cycles) == 1
    
    def test_tdd_red_phase(self, tmp_path: Path):
        """Test RED phase of TDD."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        cell.start_tdd_cycle("Test feature")
        
        test_content = "def test_feature():\n    assert False  # Intentionally failing"
        result = cell.tdd_red(test_content, "test_feature.py", "test_feature")
        
        assert result["status"] in ("success", "warning")
        assert cell.current_cycle.phase is TDDPhase.RED
    
    def test_tdd_green_phase(self, tmp_path: Path):
        """Test GREEN phase of TDD."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        cell.start_tdd_cycle("Calculator add")
        
        # First write a test
        test_content = "from calculator import add\ndef test_add():\n    assert add(2, 3) == 5"
        cell.tdd_red(test_content, "test_calc.py", "test_add")
        
        # Then implement
        impl_content = "def add(a, b):\n    return a + b"
        result = cell.tdd_green(impl_content, "calculator.py")
        
        assert cell.current_cycle.phase is TDDPhase.GREEN
    
    def test_tdd_refactor_phase(self, tmp_path: Path):
        """Test REFACTOR phase of TDD."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        cell.start_tdd_cycle("Refactor test")
        
        # Create test file
        test_content = "def test_simple():\n    assert True"
        cell.write_code("test_ref.py", test_content)
        cell.current_cycle.test_file = "test_ref.py"
        
        # Create implementation file
        cell.write_code("ref.py", "x = 1")
        
        # Refactor the implementation
        result = cell.tdd_refactor("x = 2  # improved", "ref.py")
        
        assert result["status"] == "success"
        assert result["phase"] == "refactor"
        # After a successful refactor, the cycle advances to start
        # a new iteration (RED phase) with an incremented iteration count
        assert cell.current_cycle.iterations >= 1
        assert cell.current_cycle.phase is TDDPhase.RED
    
    def test_complete_tdd_cycle(self, tmp_path: Path):
        """Test completing a TDD cycle."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        cell.start_tdd_cycle("Complete feature")
        
        result = cell.complete_tdd_cycle()
        
        assert result["status"] == "success"
        assert cell.current_cycle is None
    
    def test_tdd_without_active_cycle(self, tmp_path: Path):
        """Test TDD operations without active cycle."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        result = cell.tdd_red("test", "test.py")
        assert result["status"] == "error"
        
        result = cell.tdd_green("impl", "impl.py")
        assert result["status"] == "error"
        
        result = cell.tdd_refactor("new", "file.py")
        assert result["status"] == "error"
        
        result = cell.complete_tdd_cycle()
        assert result["status"] == "error"
    
    def test_run_tests(self, tmp_path: Path):
        """Test running tests."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        # Create a passing test
        test_file = tmp_path / "test_pass.py"
        test_file.write_text("def test_pass():\n    assert True")
        
        result = cell.run_tests(str(test_file))
        
        # Should at least execute
        assert "passed" in result or "stdout" in result
    
    # ==================== Engineering Workflow ====================
    
    def test_engineering_workflow(self, tmp_path: Path):
        """Test full engineering workflow."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        result = cell.engineering_workflow("Build a feature")
        
        assert result["status"] == "complete"
        assert result["goal"] == "Build a feature"
        assert len(result["steps"]) == 5
        
        phases = [s["phase"] for s in result["steps"]]
        assert phases == ["plan", "implement", "test", "verify", "refactor"]
    
    # ==================== Error Handling ====================
    
    def test_no_code_organelle_error(self, tmp_path: Path):
        """Test operations when code organelle is missing."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        cell.code = None
        
        result = cell.read_code("file.py")
        assert result["status"] == "error"
        
        result = cell.write_code("file.py", "content")
        assert result["status"] == "error"
        
        result = cell.patch_code("file.py", "old", "new")
        assert result["status"] == "error"
        
        result = cell.search_codebase("query")
        assert result["status"] == "error"
        
        result = cell.run_command("echo test")
        assert result["status"] == "error"
        
        result = cell.validate_file_syntax("file.py")
        assert result["status"] == "error"


# =========================================================================
# Integration tests
# =========================================================================

class TestArtisanIntegration:
    """Integration tests for ArtisanCell with real file operations."""
    
    def test_full_tdd_cycle(self, tmp_path: Path):
        """Test a complete TDD cycle with real files."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        cell.activate()
        
        # Start cycle
        cell.start_tdd_cycle("Implement multiply function")
        
        # RED: Write failing test
        test_content = """from calc import multiply

def test_multiply():
    assert multiply(3, 4) == 12
    assert multiply(-2, 3) == -6
"""
        cell.tdd_red(test_content, "test_calc.py", "test_multiply")
        
        # GREEN: Implement function
        impl_content = """def multiply(a, b):
    return a * b
"""
        result = cell.tdd_green(impl_content, "calc.py")
        
        # Verify implementation exists
        assert (tmp_path / "calc.py").exists()
        assert (tmp_path / "test_calc.py").exists()
    
    def test_file_history_tracking(self, tmp_path: Path):
        """Test that file history is tracked."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        # Write initial content
        cell.write_code("history.py", "version = 1")
        
        # Overwrite
        cell.write_code("history.py", "version = 2")
        
        # Check history
        assert "history.py" in cell.code.file_history
        assert len(cell.code.file_history["history.py"]) == 1
        assert cell.code.file_history["history.py"][0] == "version = 1"
    
    def test_patch_history_tracking(self, tmp_path: Path):
        """Test that patch operations track history."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        # Create file
        cell.write_code("patch_hist.py", "x = 1")
        
        # Patch it
        cell.patch_code("patch_hist.py", "x = 1", "x = 2")
        
        # Check history
        assert "patch_hist.py" in cell.code.file_history
        assert cell.code.file_history["patch_hist.py"][0] == "x = 1"
    
    def test_multiple_cycles(self, tmp_path: Path):
        """Test managing multiple TDD cycles."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        cycle1 = cell.start_tdd_cycle("Feature A")
        cycle2 = cell.start_tdd_cycle("Feature B")
        
        assert len(cell.tdd_cycles) == 2
        assert cell.current_cycle is cycle2
        
        cell.complete_tdd_cycle()
        assert cell.current_cycle is None
        assert len(cell.tdd_cycles) == 2


# =========================================================================
# Syntax validation tests
# =========================================================================

class TestPythonSyntaxValidation:
    """Tests for Python syntax validation."""
    
    def test_valid_function(self):
        """Test validating a valid function."""
        cell = ArtisanCell(id="artisan_1")
        code = """
def add(a, b):
    '''Add two numbers.'''
    return a + b
"""
        result = cell.validate_python_syntax(code)
        assert result["valid"] is True
    
    def test_valid_class(self):
        """Test validating a valid class."""
        cell = ArtisanCell(id="artisan_1")
        code = """
class Calculator:
    def __init__(self):
        self.value = 0
    
    def add(self, x):
        self.value += x
"""
        result = cell.validate_python_syntax(code)
        assert result["valid"] is True
    
    def test_invalid_missing_colon(self):
        """Test detecting missing colon."""
        cell = ArtisanCell(id="artisan_1")
        code = "def foo()\n    pass"
        
        result = cell.validate_python_syntax(code)
        assert result["valid"] is False
        assert len(result["errors"]) > 0
    
    def test_invalid_indentation(self):
        """Test detecting indentation errors."""
        cell = ArtisanCell(id="artisan_1")
        code = """
def foo():
  return 1
    return 2
"""
        result = cell.validate_python_syntax(code)
        assert result["valid"] is False
    
    def test_invalid_unclosed_paren(self):
        """Test detecting unclosed parenthesis."""
        cell = ArtisanCell(id="artisan_1")
        code = "x = (1 + 2"
        
        result = cell.validate_python_syntax(code)
        assert result["valid"] is False


# =========================================================================
# Terminal command tests
# =========================================================================

class TestTerminalCommands:
    """Tests for terminal command execution."""
    
    def test_echo_command(self, tmp_path: Path):
        """Test echo command."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        result = cell.run_command("echo hello_world")
        
        assert result["status"] == "success"
        assert "hello_world" in result.get("stdout", "")
    
    def test_python_version(self, tmp_path: Path):
        """Test getting Python version."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        result = cell.run_command("python --version")
        
        # May fail if python not in PATH, but should not crash
        assert "status" in result
    
    def test_list_files(self, tmp_path: Path):
        """Test listing files."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        (tmp_path / "file1.txt").write_text("content1")
        (tmp_path / "file2.txt").write_text("content2")
        
        result = cell.run_command("dir")
        
        assert result["status"] == "success"


# =========================================================================
# Edge cases
# =========================================================================

class TestEdgeCases:
    """Edge case tests."""
    
    def test_empty_file_write(self, tmp_path: Path):
        """Test writing empty content."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        result = cell.write_code("empty.py", "")
        
        assert result["status"] == "success"
        assert (tmp_path / "empty.py").exists()
        assert (tmp_path / "empty.py").read_text() == ""
    
    def test_unicode_content(self, tmp_path: Path):
        """Test writing unicode content."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        content = "# 你好世界\nprint('こんにちは')"
        result = cell.write_code("unicode.py", content)
        
        assert result["status"] == "success"
        read_result = cell.read_code("unicode.py")
        assert read_result["status"] == "success"
        assert "你好" in read_result["content"]
    
    def test_large_file_read(self, tmp_path: Path):
        """Test reading a larger file."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        # Create a file with many lines
        content = "\n".join([f"line_{i}" for i in range(1000)])
        cell.write_code("large.py", content)
        
        result = cell.read_code("large.py")
        
        assert result["status"] == "success"
        assert "line_0" in result["content"]
        assert "line_999" in result["content"]
    
    def test_nested_directories(self, tmp_path: Path):
        """Test operations in nested directories."""
        cell = ArtisanCell(id="artisan_1", workspace=tmp_path)
        
        # Write in nested dir
        result = cell.write_code("a/b/c/deep.py", "deep = True")
        assert result["status"] == "success"
        
        # Read from nested dir
        read_result = cell.read_code("a/b/c/deep.py")
        assert read_result["status"] == "success"
        
        # Search in nested dir
        search_result = cell.search_codebase("deep", path="a")
        assert search_result["status"] == "success"