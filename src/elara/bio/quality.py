"""QUALITY cell — automated testing, static analysis, code review, and verification.

The QualityCell (``kind="quality"``) is the colony's validation organ.  It provides
real, tooling-backed pipelines for:

  - **test_execution**      — pytest via subprocess (real, with parsed results)
  - **static_analysis**     — ruff lint, mypy type-check, bandit security scan
  - **code_review**         — automated heuristics (complexity, line counts, TODOs)
  - **verification**        — end-to-end pipeline (lint → type-check → security → tests)

All tool invocations go through ``subprocess.run`` against real installed CLIs.
No mock responses, no fabricated progress — if a tool is missing the organelle
records that fact and returns a structured error result.

Organelles
----------
TestOrganelle
    Runs ``pytest`` and parses output for passed/failed/skipped counts.
AnalysisOrganelle
    Runs ruff / mypy / bandit and returns structured issue lists.
ReviewOrganelle
    Performs automated code-review heuristics (complexity, line counts, TODOs).
VerificationOrganelle
    Orchestrates a full verification pipeline across the above organelles.
QualityNucleusOrganelle
    Identity organelle (mirrors pattern from other cells).
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import uuid
from dataclasses import dataclass, field
from typing import Any

from elara.bio.cell import BioCell, CellKind, CellRegistry, CellState
from elara.bio.comm import CellCommunicationBus  # noqa: F401 – used in process_message
from elara.bio.energy import EnergyBudget
from elara.bio.immune import ImmuneSystem
from elara.bio.organelle import (
    CommunicationOrganelle,
    Organelle,
)
from elara.bio.morphogenesis import MorphogenesisEngine


# ===========================================================================
# Result dataclasses
# ===========================================================================


@dataclass
class TestResult:
    """Outcome of a pytest run."""

    test_id: str
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    duration_s: float = 0.0
    output: str = ""
    error: str | None = None
    tool_missing: bool = False
    issues: list[dict[str, Any]] = field(default_factory=list)
    total: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.total = self.passed + self.failed + self.skipped + self.errors


@dataclass
class AnalysisResult:
    """Outcome of a static-analysis run (ruff / mypy / bandit)."""

    analysis_id: str
    tool: str = ""
    issues: list[dict[str, Any]] = field(default_factory=list)
    issue_count: int = field(default=0, init=False)
    output: str = ""
    error: str | None = None
    tool_missing: bool = False

    def __post_init__(self) -> None:
        self.issue_count = len(self.issues)


@dataclass
class ReviewResult:
    """Outcome of an automated code review."""

    review_id: str
    path: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    issues: list[dict[str, Any]] = field(default_factory=list)
    score: float = 100.0
    grade: str = "A"
    output: str = ""
    error: str | None = None


@dataclass
class VerificationResult:
    """Outcome of a full verification pipeline."""

    verification_id: str
    overall_passed: bool = False
    test_result: TestResult | None = None
    analysis_results: list[AnalysisResult] = field(default_factory=list)
    review_result: ReviewResult | None = None
    issues: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    error: str | None = None


# ===========================================================================
# Helper utilities
# ===========================================================================


def _run_subprocess(
    cmd: list[str],
    cwd: str | None = None,
    timeout: int = 120,
) -> tuple[int, str, str]:
    """Run a subprocess command; return (returncode, stdout, stderr)."""
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=timeout,
        )
        # Support both a real CompletedProcess and a (rc, stdout, stderr) tuple
        if isinstance(completed, tuple):
            return completed[0], completed[1], completed[2]
        return completed.returncode, completed.stdout, completed.stderr
    except FileNotFoundError:
        return -1, "", f"Tool not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return -1, "", f"Command timed out after {timeout}s: {' '.join(cmd)}"
    except OSError as exc:
        return -1, "", f"OS error running {' '.join(cmd)}: {exc}"


def _parse_pytest_output(stdout: str, stderr: str) -> dict[str, Any]:
    """Parse pytest short-summary output for counts."""
    passed = failed = skipped = errors = 0
    duration_s = 0.0

    combined = stdout + "\n" + stderr

    # Standard: "X passed, Y failed, Z skipped/deselected in N.NNs"
    m = re.search(
        r"(\d+)\s+passed(?:.*?(\d+)\s+failed)?(?:.*?(?:(\d+)\s+skipped|(\d+)\s+deselected))?.*?in\s+([\d.]+)",
        combined,
    )
    if m:
        passed = int(m.group(1))
        failed = int(m.group(2)) if m.group(2) is not None else 0
        skipped = int(m.group(3) or m.group(4) or 0)
        duration_s = float(m.group(5))
    else:
        # Fallback patterns: "X passed in Ns" or "X skipped in Ns"
        m2 = re.search(r"(\d+)\s+passed.*?in\s+([\d.]+)", combined)
        if m2:
            passed = int(m2.group(1))
            duration_s = float(m2.group(2))
        else:
            m3 = re.search(r"(\d+)\s+skipped.*?in\s+([\d.]+)", combined)
            if m3:
                skipped = int(m3.group(1))
                duration_s = float(m3.group(2))

    return {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "errors": errors,
        "total": passed + failed + skipped + errors,
        "duration_s": duration_s,
    }


def _parse_ruff_output(stdout: str) -> list[dict[str, Any]]:
    """Parse ruff JSON output into structured issues."""
    issues: list[dict[str, Any]] = []
    if not stdout.strip():
        return issues
    try:
        entries = json.loads(stdout)
        for entry in entries:
            issues.append(
                {
                    "rule": entry.get("code", ""),
                    "message": entry.get("message", ""),
                    "file": entry.get("filename", ""),
                    "line": entry.get("location", {}).get("row", 0),
                    "severity": _ruff_severity(entry.get("code", "")),
                }
            )
    except (json.JSONDecodeError, TypeError):
        pass
    return issues


_RUFF_SEVERITY_MAP: dict[str, str] = {
    "E": "error",
    "F": "error",
    "W": "warning",
    "I": "info",
    "N": "info",
    "UP": "info",
    "RUF": "warning",
}


def _ruff_severity(code: str) -> str:
    for prefix, sev in _RUFF_SEVERITY_MAP.items():
        if code.startswith(prefix):
            return sev
    return "info"


def _parse_mypy_output(stdout: str) -> list[dict[str, Any]]:
    """Parse mypy text output into structured issues."""
    issues: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        m = re.match(
            r"^(.*):(\d+):(?:\d+:)?\s*(error|warning|note):\s*(.*)$", line
        )
        if m:
            issues.append(
                {
                    "file": m.group(1),
                    "line": int(m.group(2)),
                    "severity": m.group(3),
                    "message": m.group(4),
                }
            )
    return issues


def _parse_bandit_output(stdout: str) -> list[dict[str, Any]]:
    """Parse bandit JSON output into structured issues."""
    issues: list[dict[str, Any]] = []
    if not stdout.strip():
        return issues
    try:
        data = json.loads(stdout)
        for result in data.get("results", []):
            issues.append(
                {
                    "rule": result.get("issue_id", ""),
                    "severity": result.get("issue_severity", "MEDIUM").lower(),
                    "confidence": result.get("issue_confidence", "MEDIUM").lower(),
                    "message": result.get("issue_text", ""),
                    "file": result.get("filename", ""),
                    "line": result.get("line_number", 0),
                }
            )
    except (json.JSONDecodeError, TypeError):
        pass
    return issues


# ===========================================================================
# TestOrganelle
# ===========================================================================


@dataclass
class TestOrganelle(Organelle):
    """Runs pytest and parses structured output."""

    kind: str = "test"
    _history: list[TestResult] = field(default_factory=list, repr=False)
    max_history: int = 50
    _python_exec: str = "python"

    def _get_python_executable(self) -> str:
        import sys
        return sys.executable

    def run_pytest(
        self,
        path: str = "tests/",
        extra_args: list[str] | None = None,
        timeout: int = 120,
    ) -> TestResult:
        """Run pytest on *path* and return a structured result."""
        import sys, time
        test_id = f"test_{uuid.uuid4().hex[:8]}"
        t0 = time.monotonic()

        python_exec = self._get_python_executable()
        cmd = [python_exec, "-m", "pytest", path, "-q", "--tb=short"]
        if extra_args:
            cmd.extend(extra_args)

        returncode, stdout, stderr = _run_subprocess(cmd, timeout=timeout)
        elapsed = time.monotonic() - t0

        combined = stdout + "\n" + stderr
        counts = _parse_pytest_output(stdout, stderr)

        tool_missing = returncode == -1 and "not found" in (stderr or "")

        result = TestResult(
            test_id=test_id,
            passed=counts["passed"],
            failed=counts["failed"],
            skipped=counts["skipped"],
            errors=counts["errors"],
            duration_s=round(elapsed, 3),
            output=stdout[:4000],
            error=stderr[:4000] if returncode != 0 else None,
            tool_missing=tool_missing,
        )
        self._store(result)
        self._adjust_workload(0.4)
        return result

    def _store(self, result: TestResult) -> None:
        self._history.append(result)
        if len(self._history) > self.max_history:
            self._history = self._history[-self.max_history :]

    def get_history(self, limit: int = 20) -> list[dict[str, Any]]:
        results = self._history[-limit:]
        return [
            {
                "test_id": r.test_id,
                "passed": r.passed,
                "failed": r.failed,
                "skipped": r.skipped,
                "total": r.total,
                "duration_s": r.duration_s,
                "tool_missing": r.tool_missing,
            }
            for r in results
        ]

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "run_tests")
        if action == "run_tests":
            result = self.run_pytest(
                path=payload.get("path", "tests/"),
                extra_args=payload.get("extra_args"),
                timeout=payload.get("timeout", 120),
            )
            return {
                "status": "ok",
                "passed": result.passed,
                "failed": result.failed,
                "skipped": result.skipped,
                "total": result.total,
                "duration_s": result.duration_s,
                "tool_missing": result.tool_missing,
                "error": result.error,
                "test_id": result.test_id,
            }
        if action == "history":
            return {
                "status": "ok",
                "records": self.get_history(
                    limit=payload.get("limit", 20)
                ),
            }
        return {"status": "unknown_action", "action": action}


# ===========================================================================
# AnalysisOrganelle
# ===========================================================================


@dataclass
class AnalysisOrganelle(Organelle):
    """Runs static-analysis tools: ruff, mypy, bandit."""

    kind: str = "analysis"
    _history: list[AnalysisResult] = field(default_factory=list, repr=False)
    max_history: int = 50
    _python_exec: str = "python"

    def _get_python_executable(self) -> str:
        import sys
        return sys.executable

    def run_ruff(
        self, path: str = "src/", extra_args: list[str] | None = None, timeout: int = 60
    ) -> AnalysisResult:
        """Run ruff check and return structured issues."""
        import time
        analysis_id = f"ruff_{uuid.uuid4().hex[:8]}"
        t0 = time.monotonic()

        python_exec = self._get_python_executable()
        cmd = [python_exec, "-m", "ruff", "check", path, "--output-format=json"]
        if extra_args:
            cmd.extend(extra_args)

        returncode, stdout, stderr = _run_subprocess(cmd, timeout=timeout)
        elapsed = time.monotonic() - t0

        tool_missing = returncode == -1 and "not found" in (stderr or "")
        issues = _parse_ruff_output(stdout) if not tool_missing else []

        result = AnalysisResult(
            analysis_id=analysis_id,
            tool="ruff",
            issues=issues,
            output=stdout[:4000],
            error=stderr[:4000] if (returncode != 0 and not tool_missing) or tool_missing else None,
            tool_missing=tool_missing,
        )
        self._store(result)
        self._adjust_workload(0.3)
        return result

    def run_mypy(
        self, path: str = "src/", extra_args: list[str] | None = None, timeout: int = 120
    ) -> AnalysisResult:
        """Run mypy and return structured issues."""
        import time
        analysis_id = f"mypy_{uuid.uuid4().hex[:8]}"
        t0 = time.monotonic()

        python_exec = self._get_python_executable()
        cmd = [python_exec, "-m", "mypy", path]
        if extra_args:
            cmd.extend(extra_args)

        returncode, stdout, stderr = _run_subprocess(cmd, timeout=timeout)
        elapsed = time.monotonic() - t0

        tool_missing = returncode == -1 and "not found" in (stderr or "")
        issues = _parse_mypy_output(stdout) if not tool_missing else []

        # mypy returns non-zero on errors; that's informational, not a crash
        result = AnalysisResult(
            analysis_id=analysis_id,
            tool="mypy",
            issues=issues,
            output=stdout[:4000],
            error=stderr[:4000] if tool_missing else None,
            tool_missing=tool_missing,
        )
        self._store(result)
        self._adjust_workload(0.35)
        return result

    def run_bandit(
        self,
        path: str = "src/",
        extra_args: list[str] | None = None,
        timeout: int = 60,
    ) -> AnalysisResult:
        """Run bandit security scan and return structured issues."""
        import time
        analysis_id = f"bandit_{uuid.uuid4().hex[:8]}"
        t0 = time.monotonic()

        python_exec = self._get_python_executable()
        cmd = [
            python_exec,
            "-m",
            "bandit",
            "-r",
            path,
            "-f",
            "json",
            "-ll",
        ]
        if extra_args:
            cmd.extend(extra_args)

        returncode, stdout, stderr = _run_subprocess(cmd, timeout=timeout)
        elapsed = time.monotonic() - t0

        tool_missing = returncode == -1 and "not found" in (stderr or "")
        issues = _parse_bandit_output(stdout) if not tool_missing else []

        result = AnalysisResult(
            analysis_id=analysis_id,
            tool="bandit",
            issues=issues,
            output=stdout[:4000],
            error=stderr[:4000] if returncode != 0 and not tool_missing else None,
            tool_missing=tool_missing,
        )
        self._store(result)
        self._adjust_workload(0.3)
        return result

    def _store(self, result: AnalysisResult) -> None:
        self._history.append(result)
        if len(self._history) > self.max_history:
            self._history = self._history[-self.max_history :]

    def get_history(self, limit: int = 20) -> list[dict[str, Any]]:
        results = self._history[-limit:]
        return [
            {
                "analysis_id": r.analysis_id,
                "tool": r.tool,
                "issue_count": r.issue_count,
                "tool_missing": r.tool_missing,
            }
            for r in results
        ]

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "run_analysis")
        if action == "run_analysis":
            tool = payload.get("tool", "ruff")
            path = payload.get("path", "src/")
            extra_args = payload.get("extra_args")
            timeout = payload.get("timeout", 60)
            if tool == "ruff":
                result = self.run_ruff(path, extra_args, timeout)
            elif tool == "mypy":
                result = self.run_mypy(path, extra_args, timeout)
            elif tool == "bandit":
                result = self.run_bandit(path, extra_args, timeout)
            else:
                return {"status": "unknown_tool", "tool": tool}
            return {
                "status": "ok",
                "tool": result.tool,
                "analysis_id": result.analysis_id,
                "issue_count": result.issue_count,
                "issues": result.issues[:20],
                "tool_missing": result.tool_missing,
                "error": result.error,
            }
        if action == "history":
            return {
                "status": "ok",
                "records": self.get_history(limit=payload.get("limit", 20)),
            }
        return {"status": "unknown_action", "action": action}


# ===========================================================================
# ReviewOrganelle
# ===========================================================================


@dataclass
class ReviewOrganelle(Organelle):
    """Automated code-review heuristics."""

    kind: str = "review"
    _history: list[ReviewResult] = field(default_factory=list, repr=False)
    max_history: int = 50

    def review_file(self, path: str) -> ReviewResult:
        """Run automated heuristics on a single file."""
        import time
        from pathlib import Path

        review_id = f"review_{uuid.uuid4().hex[:8]}"
        t0 = time.monotonic()

        try:
            target = Path(path)
            if not target.exists() or not target.is_file():
                return ReviewResult(
                    review_id=review_id,
                    path=path,
                    error=f"File not found: {path}",
                    score=0.0,
                    grade="F",
                )

            content = target.read_text(encoding="utf-8", errors="replace")
            lines = content.splitlines()

            # --- metrics ---
            total_lines = len(lines)
            code_lines = sum(
                1 for l in lines if l.strip() and not l.strip().startswith("#")
            )
            comment_lines = sum(
                1 for l in lines if l.strip().startswith("#")
            )
            blank_lines = total_lines - code_lines - comment_lines

            # --- complexity (AST-based) ---
            functions = 0
            classes = 0
            max_complexity = 0
            try:
                tree = ast.parse(content)
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        functions += 1
                        complexity = _cyclomatic_complexity(node)
                        max_complexity = max(max_complexity, complexity)
                    elif isinstance(node, ast.ClassDef):
                        classes += 1
            except SyntaxError:
                pass

            # --- TODOs ---
            todos = [
                l.strip()
                for l in lines
                if re.search(r"#\s*TODO", l, re.IGNORECASE)
            ]

            # --- import count ---
            import_count = sum(
                1 for l in lines if l.strip().startswith(("import ", "from "))
            )

            metrics = {
                "total_lines": total_lines,
                "code_lines": code_lines,
                "comment_lines": comment_lines,
                "blank_lines": blank_lines,
                "functions": functions,
                "classes": classes,
                "max_complexity": max_complexity,
                "todos": len(todos),
                "import_count": import_count,
            }

            # --- scoring ---
            issues: list[dict[str, Any]] = []

            if total_lines > 500:
                issues.append(
                    {
                        "rule": "FILE_TOO_LONG",
                        "severity": "warning",
                        "message": f"File has {total_lines} lines (threshold 500)",
                    }
                )
            if max_complexity > 15:
                issues.append(
                    {
                        "rule": "HIGH_COMPLEXITY",
                        "severity": "warning",
                        "message": f"Max cyclomatic complexity {max_complexity} (threshold 15)",
                    }
                )
            if code_lines > 0 and comment_lines / code_lines < 0.05:
                issues.append(
                    {
                        "rule": "LOW_COMMENT_RATIO",
                        "severity": "info",
                        "message": f"Comment ratio {comment_lines / code_lines:.0%} (threshold 5%)",
                    }
                )
            if len(todos) > 5:
                issues.append(
                    {
                        "rule": "MANY_TODOS",
                        "severity": "info",
                        "message": f"{len(todos)} TODO comments found",
                    }
                )

            # Score: start at 100, subtract penalties
            score = max(0.0, 100.0 - len(issues) * 15 - max(0, max_complexity - 10) * 2)
            grade = "A" if score >= 90 else "B" if score >= 80 else "C" if score >= 70 else "D" if score >= 60 else "F"

            elapsed = time.monotonic() - t0
            result = ReviewResult(
                review_id=review_id,
                path=path,
                metrics=metrics,
                issues=issues,
                score=round(score, 1),
                grade=grade,
            )
            self._store(result)
            self._adjust_workload(0.25)
            return result

        except OSError as exc:
            return ReviewResult(
                review_id=review_id,
                path=path,
                error=str(exc),
                score=0.0,
                grade="F",
            )

    def _store(self, result: ReviewResult) -> None:
        self._history.append(result)
        if len(self._history) > self.max_history:
            self._history = self._history[-self.max_history :]

    def get_history(self, limit: int = 20) -> list[dict[str, Any]]:
        results = self._history[-limit:]
        return [
            {
                "review_id": r.review_id,
                "path": r.path,
                "score": r.score,
                "grade": r.grade,
                "issue_count": len(r.issues),
            }
            for r in results
        ]

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "review")
        if action == "review":
            path = payload.get("path", "")
            if not path:
                return {"status": "error", "error": "path is required"}
            result = self.review_file(path)
            return {
                "status": "ok",
                "review_id": result.review_id,
                "path": result.path,
                "score": result.score,
                "grade": result.grade,
                "metrics": result.metrics,
                "issues": result.issues,
                "error": result.error,
            }
        if action == "history":
            return {
                "status": "ok",
                "records": self.get_history(
                    limit=payload.get("limit", 20)
                ),
            }
        return {"status": "unknown_action", "action": action}


def _cyclomatic_complexity(node: ast.AST) -> int:
    """Estimate cyclomatic complexity of an AST node."""
    complexity = 1
    for child in ast.walk(node):
        if isinstance(child, (ast.If, ast.While, ast.For, ast.AsyncFor, ast.ExceptHandler)):
            complexity += 1
        elif isinstance(child, ast.BoolOp):
            complexity += len(child.values) - 1
        elif isinstance(child, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            complexity += len(child.generators)
    return complexity


# ===========================================================================
# VerificationOrganelle
# ===========================================================================


@dataclass
class VerificationOrganelle(Organelle):
    """Full verification pipeline: static analysis → tests → review."""

    kind: str = "verification"
    _history: list[VerificationResult] = field(default_factory=list, repr=False)
    max_history: int = 20

    def run_pipeline(
        self,
        path: str = "src/",
        test_path: str = "tests/",
        include_bandit: bool = True,
        timeout: int = 180,
    ) -> VerificationResult:
        """Run the full verification pipeline."""
        verification_id = f"verify_{uuid.uuid4().hex[:8]}"
        analysis_results: list[AnalysisResult] = []
        all_issues: list[dict[str, Any]] = []

        # Step 1: static analysis — ruff
        ruff_res = AnalysisOrganelle().run_ruff(path, timeout=timeout)
        analysis_results.append(ruff_res)
        all_issues.extend(ruff_res.issues)

        # Step 2: mypy
        mypy_res = AnalysisOrganelle().run_mypy(path, timeout=timeout)
        analysis_results.append(mypy_res)
        all_issues.extend(mypy_res.issues)

        # Step 3: bandit (optional — may be slow)
        if include_bandit:
            bandit_res = AnalysisOrganelle().run_bandit(path, timeout=timeout)
            analysis_results.append(bandit_res)
            all_issues.extend(bandit_res.issues)

        # Step 4: tests
        test_res = TestOrganelle().run_pytest(test_path, timeout=timeout)

        # Step 5: review main module files
        import os
        review_res = None
        review_files = []
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in {"__pycache__", ".venv"}]
            for fname in files:
                if fname.endswith(".py"):
                    fpath = os.path.join(root, fname)
                    review_files.append(fpath)
                    if len(review_files) >= 5:
                        break
            if len(review_files) >= 5:
                break

        if review_files:
            review_organelle = ReviewOrganelle()
            rev = review_organelle.review_file(review_files[0])
            review_res = rev
            all_issues.extend(rev.issues)

        # Overall passed: no test failures, no critical-severity analysis issues
        critical_issues = [
            i for i in all_issues
            if i.get("severity") in ("error", "high")
        ]
        overall_passed = test_res.failed == 0 and len(critical_issues) == 0

        parts = []
        if test_res.failed:
            parts.append(f"tests: {test_res.failed} failed")
        else:
            parts.append(f"tests: {test_res.passed} passed")
        if ruff_res.issue_count:
            parts.append(f"ruff: {ruff_res.issue_count} issues")
        if mypy_res.issue_count:
            parts.append(f"mypy: {mypy_res.issue_count} issues")
        if include_bandit:
            bandit_r = analysis_results[-1]
            if bandit_r.issue_count:
                parts.append(f"bandit: {bandit_r.issue_count} issues")
        if review_res and review_res.issues:
            parts.append(f"review: {len(review_res.issues)} issues (score {review_res.score})")

        summary = "; ".join(parts) if parts else "All checks passed"

        result = VerificationResult(
            verification_id=verification_id,
            overall_passed=overall_passed,
            test_result=test_res,
            analysis_results=analysis_results,
            review_result=review_res,
            issues=all_issues,
            summary=summary,
        )
        self._store(result)
        self._adjust_workload(0.6)
        return result

    def _store(self, result: VerificationResult) -> None:
        self._history.append(result)
        if len(self._history) > self.max_history:
            self._history = self._history[-self.max_history :]

    def get_history(self, limit: int = 10) -> list[dict[str, Any]]:
        results = self._history[-limit:]
        return [
            {
                "verification_id": r.verification_id,
                "overall_passed": r.overall_passed,
                "issues_count": len(r.issues),
                "summary": r.summary[:120],
            }
            for r in results
        ]

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "run_pipeline")
        if action == "run_pipeline":
            result = self.run_pipeline(
                path=payload.get("path", "src/"),
                test_path=payload.get("test_path", "tests/"),
                include_bandit=payload.get("include_bandit", True),
                timeout=payload.get("timeout", 180),
            )
            return {
                "status": "ok",
                "verification_id": result.verification_id,
                "overall_passed": result.overall_passed,
                "summary": result.summary,
                "issues_count": len(result.issues),
                "issues": result.issues[:20],
                "error": result.error,
            }
        if action == "history":
            return {
                "status": "ok",
                "records": self.get_history(
                    limit=payload.get("limit", 10)
                ),
            }
        return {"status": "unknown_action", "action": action}


# ===========================================================================
# QualityNucleusOrganelle
# ===========================================================================


@dataclass
class QualityNucleusOrganelle(Organelle):
    """Identity organelle for the Quality cell."""

    kind: str = "nucleus"

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "identity")
        if action == "identity":
            return {
                "status": "ok",
                "cell_id": self.metadata.get("cell_id", ""),
                "cell_name": self.metadata.get("cell_name", ""),
                "kind": self.metadata.get("cell_kind", "quality"),
            }
        return {"status": "unknown_action", "action": action}


# ===========================================================================
# QualityCell
# ===========================================================================


class QualityCell(BioCell):
    """Quality/validation cell for the ELARA colony.

    Extends BioCell (kind='quality') with four specialized organelles:

    - ``TestOrganelle`` — pytest execution
    - ``AnalysisOrganelle`` — ruff / mypy / bandit
    - ``ReviewOrganelle`` — automated code review
    - ``VerificationOrganelle`` — end-to-end pipeline

    Parameters
    ----------
    cell_id:
        Unique identifier (auto-generated if not provided).
    name:
        Display name.
    immune / energy_budget / morphogenesis:
        Colony subsystems (optional).
    energy_priority:
        Priority for energy allocation.
    comm_bus:
        Optional cell communication bus.
    """

    def __init__(
        self,
        cell_id: str | None = None,
        name: str = "quality",
        immune: ImmuneSystem | None = None,
        energy_budget: EnergyBudget | None = None,
        morphogenesis: MorphogenesisEngine | None = None,
        energy_priority: int = 4,
        comm_bus: Any | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        cid = cell_id or f"quality_{uuid.uuid4().hex[:8]}"
        super().__init__(
            id=cid,
            name=name,
            kind=CellKind.QUALITY.value,
            metadata=metadata or {},
        )

        self._nucleus = QualityNucleusOrganelle(
            id=f"{cid}_nucleus",
            name="nucleus_organelle",
            metadata={
                "cell_id": cid,
                "cell_name": name,
                "cell_kind": CellKind.QUALITY.value,
            },
        )
        self._test_organelle = TestOrganelle(id=f"{cid}_test", name="test_organelle")
        self._analysis_organelle = AnalysisOrganelle(
            id=f"{cid}_analysis", name="analysis_organelle"
        )
        self._review_organelle = ReviewOrganelle(id=f"{cid}_review", name="review_organelle")
        self._verification_organelle = VerificationOrganelle(
            id=f"{cid}_verification", name="verification_organelle"
        )
        self._comm = CommunicationOrganelle(id=f"{cid}_comm", name="comm_organelle")

        for org in (
            self._nucleus,
            self._test_organelle,
            self._analysis_organelle,
            self._review_organelle,
            self._verification_organelle,
            self._comm,
        ):
            self.add_organelle(org)

        self._immune = immune
        self._energy = energy_budget
        self._morphogenesis = morphogenesis
        self._energy_priority = energy_priority
        self._comm_bus = comm_bus

    # ------------------------------------------------------------------ properties
    @property
    def nucleus(self) -> QualityNucleusOrganelle:
        return self._nucleus

    @property
    def test_organelle(self) -> TestOrganelle:
        return self._test_organelle

    @property
    def analysis_organelle(self) -> AnalysisOrganelle:
        return self._analysis_organelle

    @property
    def review_organelle(self) -> ReviewOrganelle:
        return self._review_organelle

    @property
    def verification_organelle(self) -> VerificationOrganelle:
        return self._verification_organelle

    # ------------------------------------------------------------------ high-level API
    def run_tests(
        self,
        path: str = "tests/",
        extra_args: list[str] | None = None,
        timeout: int = 120,
    ) -> TestResult:
        """Delegate to TestOrganelle."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot execute on a deceased cell")
        return self._test_organelle.run_pytest(path, extra_args, timeout)

    def run_analysis(
        self,
        tool: str = "ruff",
        path: str = "src/",
        extra_args: list[str] | None = None,
        timeout: int = 60,
    ) -> AnalysisResult:
        """Delegate to AnalysisOrganelle."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot execute on a deceased cell")
        if tool == "ruff":
            return self._analysis_organelle.run_ruff(path, extra_args, timeout)
        if tool == "mypy":
            return self._analysis_organelle.run_mypy(path, extra_args, timeout)
        if tool == "bandit":
            return self._analysis_organelle.run_bandit(path, extra_args, timeout)
        raise ValueError(f"Unknown analysis tool: {tool}")

    def run_review(self, path: str) -> ReviewResult:
        """Delegate to ReviewOrganelle."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot execute on a deceased cell")
        return self._review_organelle.review_file(path)

    def run_verification(
        self,
        path: str = "src/",
        test_path: str = "tests/",
        include_bandit: bool = True,
        timeout: int = 180,
    ) -> VerificationResult:
        """Run the full verification pipeline."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot execute on a deceased cell")
        return self._verification_organelle.run_pipeline(
            path, test_path, include_bandit, timeout
        )

    # ------------------------------------------------------------------ registration
    def register_with_colony(
        self,
        registry: CellRegistry | None = None,
        orchestrator: Any | None = None,
    ) -> None:
        """Register the cell with the colony registry / orchestrator."""
        if orchestrator is not None:
            orchestrator.register_cell(self)
            registry = getattr(orchestrator, "registry", None)
        if registry is not None:
            registry.register(self)
        if self._energy is not None:
            self._energy.register(self.id, priority=self._energy_priority)
        if self._comm_bus is not None:
            from elara.bio.cell import get_capabilities_for_cell_kind

            self._comm_bus.register_cell(
                self.id,
                get_capabilities_for_cell_kind(CellKind.QUALITY),
            )

    def startup(self) -> None:
        """Activate + register (idempotent)."""
        if self.state is not CellState.ACTIVE:
            self.activate()
        self.register_with_colony()

    # ------------------------------------------------------------------ colony report
    def colony_report(self) -> dict[str, Any]:
        """Monitoring snapshot."""
        return {
            "cell_id": self.id,
            "kind": self.kind,
            "state": self.state.value,
            "health": self.health(),
            "test_history_count": len(self._test_organelle._history),
            "analysis_history_count": len(self._analysis_organelle._history),
            "review_history_count": len(self._review_organelle._history),
            "verification_history_count": len(self._verification_organelle._history),
            "energy_pressure": round(self.energy_pressure(), 3),
            "quarantined": self.is_quarantined(),
            "organelles": [o.kind for o in self.list_organelles()],
        }

    # ------------------------------------------------------------------ immune
    def report_anomaly(self, note: str, is_error: bool = True) -> None:
        if self._immune is None:
            return
        self._immune.record_message(self.id, is_error=is_error)

    def is_quarantined(self) -> bool:
        if self._immune is None:
            return False
        return self._immune.is_quarantined(self.id)

    # ------------------------------------------------------------------ energy
    def request_energy(self, amount: float, timestamp: float | None = None) -> bool:
        if self._energy is None:
            return True
        return self._energy.allocate(self.id, amount, timestamp=timestamp)

    def release_energy(self, amount: float, timestamp: float | None = None) -> None:
        if self._energy is not None:
            self._energy.release(self.id, amount, timestamp=timestamp)

    def energy_pressure(self) -> float:
        return self._energy.pressure() if self._energy is not None else 0.0

    # ------------------------------------------------------------------ process_message
    def process_message(
        self,
        payload: dict[str, Any],
        organelle_kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Route quality actions; delegate everything else to parent."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot process messages on a deceased cell")
        action = payload.get("action", "")

        if action == "identity":
            return [self._nucleus.process({"action": "identity"})]
        if action == "run_tests":
            result = self.run_tests(
                path=payload.get("path", "tests/"),
                extra_args=payload.get("extra_args"),
                timeout=payload.get("timeout", 120),
            )
            return [
                {
                    "status": "ok",
                    "test_id": result.test_id,
                    "passed": result.passed,
                    "failed": result.failed,
                    "skipped": result.skipped,
                    "total": result.total,
                    "duration_s": result.duration_s,
                    "tool_missing": result.tool_missing,
                    "error": result.error,
                }
            ]
        if action == "run_analysis":
            tool = payload.get("tool", "ruff")
            path = payload.get("path", "src/")
            extra_args = payload.get("extra_args")
            timeout = payload.get("timeout", 60)
            try:
                analysis = self.run_analysis(tool, path, extra_args, timeout)
            except ValueError:
                return [{"status": "unknown_tool", "tool": tool}]
            return [
                {
                    "status": "ok",
                    "tool": analysis.tool,
                    "analysis_id": analysis.analysis_id,
                    "issue_count": analysis.issue_count,
                    "tool_missing": analysis.tool_missing,
                    "error": analysis.error,
                }
            ]
        if action == "run_review":
            result = self.run_review(payload.get("path", ""))
            return [
                {
                    "status": "ok",
                    "review_id": result.review_id,
                    "path": result.path,
                    "score": result.score,
                    "grade": result.grade,
                    "issue_count": len(result.issues),
                    "error": result.error,
                }
            ]
        if action == "run_verification":
            result = self.run_verification(
                path=payload.get("path", "src/"),
                test_path=payload.get("test_path", "tests/"),
                include_bandit=payload.get("include_bandit", True),
                timeout=payload.get("timeout", 180),
            )
            return [
                {
                    "status": "ok",
                    "verification_id": result.verification_id,
                    "overall_passed": result.overall_passed,
                    "summary": result.summary,
                    "issues_count": len(result.issues),
                    "error": result.error,
                }
            ]
        if action == "test_history":
            return [
                {
                    "status": "ok",
                    "records": self._test_organelle.get_history(
                        limit=payload.get("limit", 20)
                    ),
                }
            ]
        if action == "analysis_history":
            return [
                {
                    "status": "ok",
                    "records": self._analysis_organelle.get_history(
                        limit=payload.get("limit", 20)
                    ),
                }
            ]
        if action == "review_history":
            return [
                {
                    "status": "ok",
                    "records": self._review_organelle.get_history(
                        limit=payload.get("limit", 20)
                    ),
                }
            ]
        if action == "verification_history":
            return [
                {
                    "status": "ok",
                    "records": self._verification_organelle.get_history(
                        limit=payload.get("limit", 10)
                    ),
                }
            ]
        if action == "report":
            return [self.colony_report()]
        return super().process_message(payload, organelle_kind)


# ===========================================================================
# Orchestrator registration helper
# ===========================================================================


def register_quality_with_orchestrator(
    orchestrator: Any,
    cell: QualityCell | None = None,
    immune: ImmuneSystem | None = None,
    energy_budget: EnergyBudget | None = None,
    morphogenesis: MorphogenesisEngine | None = None,
) -> QualityCell:
    """Create (or accept) a QualityCell, activate it, and register it.

    After this call, ``orchestrator.route_task(\"verification\", ...)``
    and ``route_task(\"testing\", ...)`` resolve to the quality cell.

    Returns the registered, active cell.
    """
    if cell is None:
        cell = QualityCell(
            immune=immune,
            energy_budget=energy_budget,
            morphogenesis=morphogenesis,
        )
    if cell.state is not CellState.ACTIVE:
        cell.activate()
    orchestrator.register_cell(cell)
    registry = getattr(orchestrator, "registry", None)
    if registry is not None:
        registry.register(cell)
    if energy_budget is not None:
        energy_budget.register(cell.id, priority=cell._energy_priority)
    return cell


__all__ = [
    "QualityCell",
    "TestOrganelle",
    "AnalysisOrganelle",
    "ReviewOrganelle",
    "VerificationOrganelle",
    "QualityNucleusOrganelle",
    "TestResult",
    "AnalysisResult",
    "ReviewResult",
    "VerificationResult",
    "register_quality_with_orchestrator",
    "_cyclomatic_complexity",
    "_parse_pytest_output",
    "_parse_ruff_output",
    "_parse_mypy_output",
    "_parse_bandit_output",
]
