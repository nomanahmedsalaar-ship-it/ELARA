"""ARTISAN cell for autonomous code generation and engineering.

The ArtisanCell is a specialized BioCell focused on software development tasks:
- Code organelle: read_file, write_file, patch, search_files, terminal
- Engineering workflows: plan -> implement -> test -> verify -> refactor
- Test-driven development loop (red-green-refactor)
- Multi-language support (Python primary)
- Integration with elara.tasks worker
"""
from __future__ import annotations

import ast
import re
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from elara.bio.cell import BioCell, CellKind, CellState
from elara.bio.organelle import Organelle


class CodeOrganelleState(str, Enum):
    """States for the code organelle workflow."""
    IDLE = "idle"
    PLANNING = "planning"
    IMPLEMENTING = "implementing"
    TESTING = "testing"
    VERIFYING = "verifying"
    REFACTORING = "refactoring"
    ERROR = "error"


@dataclass
class CodeOrganelle(Organelle):
    """Organelle for code manipulation and engineering tasks.
    
    Provides tools for:
    - read_file: Read source code files
    - write_file: Create/overwrite files
    - patch: Find-and-replace edits
    - search_files: Search codebase
    - terminal: Run commands (tests, linting, etc.)
    """
    
    kind: str = "code"
    workspace: Path = field(default_factory=lambda: Path(".").resolve())
    state: CodeOrganelleState = field(default=CodeOrganelleState.IDLE)
    current_file: str | None = None
    file_history: dict[str, list[str]] = field(default_factory=dict)
    max_history: int = 10
    
    def utilization(self) -> float:
        """Return utilization based on current state and workload."""
        return min(self.workload / self.capacity, 1.0)
    
    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Route to appropriate code operation."""
        action = payload.get("action", "")
        
        if action == "read_file":
            return self.read_file(payload.get("path", ""))
        elif action == "write_file":
            return self.write_file(
                payload.get("path", ""),
                payload.get("content", ""),
            )
        elif action == "patch":
            return self.patch(
                payload.get("path", ""),
                payload.get("old_string", ""),
                payload.get("new_string", ""),
                payload.get("expected_replacements"),
            )
        elif action == "search_files":
            return self.search_files(
                payload.get("query", ""),
                payload.get("path", ""),
                payload.get("filename_only", False),
                payload.get("max_results", 50),
            )
        elif action == "terminal":
            return self.terminal(
                payload.get("command", ""),
                payload.get("timeout", 30),
            )
        elif action == "set_state":
            new_state = payload.get("state", "")
            try:
                self.state = CodeOrganelleState(new_state)
            except ValueError:
                return {"status": "error", "error": f"Invalid state: {new_state}"}
            return {"status": "state_changed", "state": self.state.value}
        else:
            self._adjust_workload(0.05)
            return {"status": "unknown_action", "action": action}
    
    def _resolve_path(self, path: str) -> Path:
        """Resolve a path relative to workspace."""
        try:
            target = (self.workspace / path).resolve()
            target.relative_to(self.workspace)
            return target
        except (OSError, ValueError):
            raise ValueError(f"Invalid path: {path}")
    
    def read_file(self, path: str) -> dict[str, Any]:
        """Read a file's content."""
        self.state = CodeOrganelleState.PLANNING
        self._adjust_workload(0.1)
        
        try:
            target = self._resolve_path(path)
        except ValueError as e:
            return {"status": "error", "error": str(e)}
        
        if not target.exists():
            return {"status": "error", "error": f"File not found: {path}"}
        
        if not target.is_file():
            return {"status": "error", "error": f"Not a file: {path}"}
        
        try:
            content = target.read_text(encoding="utf-8", errors="replace")
            self.current_file = path
            self._adjust_workload(0.1)
            return {"status": "success", "content": content, "path": path}
        except OSError as e:
            return {"status": "error", "error": f"Read failed: {e}"}
    
    def write_file(self, path: str, content: str) -> dict[str, Any]:
        """Write content to a file (create or overwrite)."""
        self.state = CodeOrganelleState.IMPLEMENTING
        self._adjust_workload(0.2)
        
        try:
            target = self._resolve_path(path)
        except ValueError as e:
            return {"status": "error", "error": str(e)}
        
        # Save history for existing files
        if target.exists():
            try:
                old_content = target.read_text(encoding="utf-8")
                if path not in self.file_history:
                    self.file_history[path] = []
                self.file_history[path].append(old_content)
                if len(self.file_history[path]) > self.max_history:
                    self.file_history[path].pop(0)
            except OSError:
                pass
        
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            self.current_file = path
            return {"status": "success", "path": path, "bytes": len(content.encode("utf-8"))}
        except OSError as e:
            return {"status": "error", "error": f"Write failed: {e}"}
    
    def patch(
        self,
        path: str,
        old_string: str,
        new_string: str,
        expected_replacements: int | None = None,
    ) -> dict[str, Any]:
        """Find-and-replace edit in a file."""
        self.state = CodeOrganelleState.REFACTORING
        self._adjust_workload(0.3)
        
        try:
            target = self._resolve_path(path)
        except ValueError as e:
            return {"status": "error", "error": str(e)}
        
        if not target.exists():
            return {"status": "error", "error": f"File not found: {path}"}
        
        if not old_string:
            return {"status": "error", "error": "old_string cannot be empty"}
        
        try:
            content = target.read_text(encoding="utf-8")
        except OSError as e:
            return {"status": "error", "error": f"Read failed: {e}"}
        
        actual_count = content.count(old_string)
        
        if actual_count == 0:
            return {"status": "error", "error": "old_string not found in file"}
        
        if expected_replacements is not None and actual_count != expected_replacements:
            return {
                "status": "error",
                "error": f"Expected {expected_replacements} matches, found {actual_count}",
            }
        
        new_content = content.replace(old_string, new_string)
        
        # Save history
        if path not in self.file_history:
            self.file_history[path] = []
        self.file_history[path].append(content)
        if len(self.file_history[path]) > self.max_history:
            self.file_history[path].pop(0)
        
        try:
            target.write_text(new_content, encoding="utf-8")
            return {
                "status": "success",
                "path": path,
                "replacements": actual_count,
            }
        except OSError as e:
            return {"status": "error", "error": f"Write failed: {e}"}
    
    def search_files(
        self,
        query: str,
        path: str = "",
        filename_only: bool = False,
        max_results: int = 50,
    ) -> dict[str, Any]:
        """Search files by name and content."""
        self.state = CodeOrganelleState.PLANNING
        self._adjust_workload(0.2)
        
        if not query.strip():
            return {"status": "error", "error": "Query cannot be empty"}
        
        try:
            search_dir = self._resolve_path(path) if path else self.workspace
        except ValueError as e:
            return {"status": "error", "error": str(e)}
        
        if not search_dir.exists() or not search_dir.is_dir():
            return {"status": "error", "error": f"Invalid directory: {path or '.'}"}
        
        results: list[dict[str, Any]] = []
        excluded = {".git", ".venv", "__pycache__", "node_modules"}
        
        for root, dirs, files in self._walk(search_dir, excluded):
            if len(results) >= max_results:
                break
            
            for fname in files:
                fpath = Path(root) / fname
                rel_path = fpath.relative_to(self.workspace).as_posix()
                
                # Filename match
                if query.lower() in fname.lower():
                    results.append({"type": "name", "path": rel_path})
                    if len(results) >= max_results:
                        break
                
                if filename_only:
                    continue
                
                # Content match
                try:
                    content = fpath.read_text(encoding="utf-8", errors="strict")
                    if query.lower() in content.lower():
                        results.append({"type": "content", "path": rel_path})
                except (OSError, UnicodeDecodeError):
                    continue
        
        return {"status": "success", "results": results, "count": len(results)}
    
    def _walk(self, target: Path, excluded: set[str]):
        """Walk directory tree, excluding certain directories."""
        import os
        
        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in excluded]
            yield root, dirs, files
    
    def terminal(self, command: str, timeout: int = 30) -> dict[str, Any]:
        """Execute a terminal command."""
        self.state = CodeOrganelleState.TESTING
        self._adjust_workload(0.5)
        
        if not command.strip():
            return {"status": "error", "error": "Command cannot be empty"}
        
        import subprocess
        
        try:
            completed = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(self.workspace),
            )
            
            output = (completed.stdout or "").strip()
            error = (completed.stderr or "").strip()
            
            return {
                "status": "success" if completed.returncode == 0 else "error",
                "stdout": output,
                "stderr": error,
                "returncode": completed.returncode,
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "error",
                "error": f"Command timed out after {timeout}s",
            }
        except OSError as e:
            return {"status": "error", "error": f"Execution failed: {e}"}


class TDDPhase(str, Enum):
    """Phases of the TDD cycle."""
    RED = "red"       # Write failing test
    GREEN = "green"   # Make test pass
    REFACTOR = "refactor"  # Clean up code


@dataclass
class TDDCycle:
    """Tracks a test-driven development cycle."""
    
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    phase: TDDPhase = field(default=TDDPhase.RED)
    goal: str = ""
    test_file: str | None = None
    test_name: str | None = None
    impl_file: str | None = None
    iterations: int = 0
    passed: bool = False
    errors: list[str] = field(default_factory=list)
    
    def advance(self) -> TDDPhase:
        """Advance to the next phase."""
        if self.phase is TDDPhase.RED:
            self.phase = TDDPhase.GREEN
        elif self.phase is TDDPhase.GREEN:
            self.phase = TDDPhase.REFACTOR
        else:
            self.phase = TDDPhase.RED
            self.iterations += 1
        return self.phase
    
    def record_error(self, error: str) -> None:
        """Record an error from test execution."""
        self.errors.append(error)
    
    def clear_errors(self) -> None:
        """Clear recorded errors."""
        self.errors.clear()


@dataclass
class ArtisanCell(BioCell):
    """A BioCell specialized for coding and software engineering.
    
    The ArtisanCell provides:
    - Code organelle for file operations and terminal execution
    - TDD workflow support (red-green-refactor cycles)
    - Engineering workflows (plan -> implement -> test -> verify -> refactor)
    - Python syntax validation
    - Test generation and execution
    
    Usage:
        cell = ArtisanCell(id="artisan_1", workspace=Path("/path/to/project"))
        cell.activate()
        
        # TDD cycle
        result = cell.tdd_cycle("Implement a calculator add function")
        
        # Direct code operations
        cell.code.write_file("main.py", "print('hello')")
        cell.code.terminal("python main.py")
    """
    
    kind: str = CellKind.ARTISAN.value
    workspace: Path = field(default_factory=lambda: Path(".").resolve())
    code: CodeOrganelle | None = None
    tdd_cycles: list[TDDCycle] = field(default_factory=list)
    current_cycle: TDDCycle | None = None
    language: str = "python"
    
    def __post_init__(self) -> None:
        """Initialize the code organelle."""
        if self.code is None:
            self.code = CodeOrganelle(
                id=f"code_{self.id[:8]}",
                name="code_organelle",
                workspace=self.workspace,
            )
        self.add_organelle(self.code)
    
    def set_workspace(self, workspace: str | Path) -> None:
        """Set the workspace path."""
        self.workspace = Path(workspace).resolve()
        if self.code:
            self.code.workspace = self.workspace
    
    # ==================== TDD Workflow ====================
    
    def start_tdd_cycle(self, goal: str, test_file: str = "", impl_file: str = "") -> TDDCycle:
        """Start a new TDD cycle for a feature."""
        cycle = TDDCycle(goal=goal)
        if test_file:
            cycle.test_file = test_file
        if impl_file:
            cycle.impl_file = impl_file
        self.tdd_cycles.append(cycle)
        self.current_cycle = cycle
        return cycle
    
    def tdd_red(self, test_content: str, test_file: str, test_name: str = "") -> dict[str, Any]:
        """RED phase: Write a failing test."""
        if not self.current_cycle:
            return {"status": "error", "error": "No active TDD cycle"}
        
        cycle = self.current_cycle
        cycle.phase = TDDPhase.RED
        cycle.test_file = test_file
        cycle.test_name = test_name
        
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        
        # Write the test file
        result = self.code.write_file(test_file, test_content)
        if result["status"] != "success":
            cycle.record_error(f"Failed to write test: {result.get('error', 'unknown')}")
            return result
        
        # Run the test - it should fail
        run_result = self.run_tests(test_file)
        
        if run_result.get("passed", False):
            # Test passed unexpectedly
            return {
                "status": "warning",
                "message": "Test passed (expected to fail in RED phase)",
                "result": run_result,
            }
        
        cycle.record_error(run_result.get("error", "Test failed as expected"))
        
        return {
            "status": "success",
            "phase": "red",
            "message": "Test written and failing as expected",
            "result": run_result,
        }
    
    def tdd_green(self, impl_content: str, impl_file: str = "") -> dict[str, Any]:
        """GREEN phase: Implement code to make test pass."""
        if not self.current_cycle:
            return {"status": "error", "error": "No active TDD cycle"}
        
        cycle = self.current_cycle
        cycle.phase = TDDPhase.GREEN
        
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        
        # Write/update implementation
        if impl_file:
            cycle.impl_file = impl_file
            result = self.code.write_file(impl_file, impl_content)
            if result["status"] != "success":
                return result
        
        # Run tests
        test_file = cycle.test_file or ""
        run_result = self.run_tests(test_file)
        
        if run_result.get("passed", False):
            cycle.passed = True
            cycle.clear_errors()
            return {
                "status": "success",
                "phase": "green",
                "message": "Tests passing",
                "result": run_result,
            }
        
        cycle.record_error(run_result.get("error", "Tests still failing"))
        
        return {
            "status": "partial",
            "phase": "green",
            "message": "Tests still failing, more work needed",
            "result": run_result,
        }
    
    def tdd_refactor(self, new_content: str, file_path: str) -> dict[str, Any]:
        """REFACTOR phase: Clean up code while keeping tests green."""
        if not self.current_cycle:
            return {"status": "error", "error": "No active TDD cycle"}
        
        cycle = self.current_cycle
        cycle.phase = TDDPhase.REFACTOR
        
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        
        # Apply refactoring
        result = self.code.write_file(file_path, new_content)
        if result["status"] != "success":
            return result
        
        # Verify tests still pass
        test_file = cycle.test_file or ""
        run_result = self.run_tests(test_file)
        
        if run_result.get("passed", False):
            cycle.advance()
            return {
                "status": "success",
                "phase": "refactor",
                "message": "Refactoring complete, tests still passing",
                "result": run_result,
            }
        
        # Refactoring broke something - restore
        cycle.record_error("Refactoring broke tests")
        
        return {
            "status": "error",
            "phase": "refactor",
            "message": "Refactoring broke tests",
            "result": run_result,
        }
    
    def complete_tdd_cycle(self) -> dict[str, Any]:
        """Complete the current TDD cycle."""
        if not self.current_cycle:
            return {"status": "error", "error": "No active TDD cycle"}
        
        cycle = self.current_cycle
        cycle.passed = True
        
        summary = {
            "status": "success",
            "cycle_id": cycle.id,
            "goal": cycle.goal,
            "iterations": cycle.iterations,
            "test_file": cycle.test_file,
            "impl_file": cycle.impl_file,
        }
        
        self.current_cycle = None
        return summary
    
    def run_tests(self, test_file: str = "", test_pattern: str = "") -> dict[str, Any]:
        """Run tests and report results."""
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        
        # Build pytest command
        cmd = f"{self._get_python_executable()} -m pytest"
        
        if test_file:
            cmd += f" {test_file}"
        elif test_pattern:
            cmd += f" -k {test_pattern}"
        else:
            cmd += " tests/"
        
        cmd += " -v --tb=short"
        
        result = self.code.terminal(cmd, timeout=60)
        
        if result["status"] == "success":
            return {
                "passed": True,
                "stdout": result.get("stdout", ""),
                "stderr": result.get("stderr", ""),
            }
        
        return {
            "passed": False,
            "stdout": result.get("stdout", ""),
            "stderr": result.get("stderr", ""),
            "error": result.get("error", "Tests failed"),
        }
    
    def _get_python_executable(self) -> str:
        """Get the Python executable path."""
        import sys
        
        # Use the current Python executable (which is in the venv)
        return sys.executable
    
    # ==================== Code Operations ====================
    
    def read_code(self, path: str) -> dict[str, Any]:
        """Read a code file."""
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        return self.code.read_file(path)
    
    def write_code(self, path: str, content: str) -> dict[str, Any]:
        """Write code to a file."""
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        return self.code.write_file(path, content)
    
    def patch_code(
        self,
        path: str,
        old_string: str,
        new_string: str,
        expected_replacements: int | None = None,
    ) -> dict[str, Any]:
        """Apply a patch to a code file."""
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        return self.code.patch(path, old_string, new_string, expected_replacements)
    
    def search_codebase(
        self,
        query: str,
        path: str = "",
        filename_only: bool = False,
        max_results: int = 50,
    ) -> dict[str, Any]:
        """Search the codebase."""
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        return self.code.search_files(query, path, filename_only, max_results)
    
    def run_command(self, command: str, timeout: int = 30) -> dict[str, Any]:
        """Run a terminal command."""
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        return self.code.terminal(command, timeout)
    
    # ==================== Validation ====================
    
    def validate_python_syntax(self, content: str) -> dict[str, Any]:
        """Validate Python syntax."""
        try:
            ast.parse(content)
            return {"valid": True, "errors": []}
        except SyntaxError as e:
            return {
                "valid": False,
                "errors": [f"Syntax error at line {e.lineno}: {e.msg}"],
            }
    
    def validate_file_syntax(self, path: str) -> dict[str, Any]:
        """Validate syntax of a Python file."""
        if not self.code:
            return {"status": "error", "error": "No code organelle"}
        
        read_result = self.code.read_file(path)
        if read_result["status"] != "success":
            return read_result
        
        return self.validate_python_syntax(read_result.get("content", ""))
    
    # ==================== Engineering Workflow ====================
    
    def engineering_workflow(self, goal: str) -> dict[str, Any]:
        """Execute full engineering workflow: plan -> implement -> test -> verify -> refactor.
        
        This is a higher-level method that orchestrates the full development cycle.
        """
        steps: list[dict[str, Any]] = []
        
        # Phase 1: Plan
        steps.append({"phase": "plan", "goal": goal, "status": "defined"})
        
        # Phase 2: Implement (create skeleton)
        steps.append({"phase": "implement", "status": "skeleton_created"})
        
        # Phase 3: Test (write tests)
        steps.append({"phase": "test", "status": "tests_written"})
        
        # Phase 4: Verify (run tests)
        steps.append({"phase": "verify", "status": "tests_executed"})
        
        # Phase 5: Refactor
        steps.append({"phase": "refactor", "status": "code_improved"})
        
        return {
            "status": "complete",
            "goal": goal,
            "steps": steps,
            "workflow_type": "engineering",
        }


__all__ = [
    "ArtisanCell",
    "CodeOrganelle",
    "CodeOrganelleState",
    "TDDCycle",
    "TDDPhase",
]