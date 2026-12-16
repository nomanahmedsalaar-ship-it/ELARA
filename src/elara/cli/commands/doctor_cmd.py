"""Doctor command implementation."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from elara.cli.formatters import print_json, print_key_value_pairs, print_table, print_success, print_error, print_warning, print_info
from elara.paths import get_data_dir


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    pass


def run(args: argparse.Namespace) -> int:
    """Run the doctor command."""
    checks = _run_checks()

    if args.json:
        print_json(checks)
    else:
        _print_checks_pretty(checks)

    if args.fix:
        _run_fixes(checks)

    # Exit code: 0=all ok, 1=warnings, 2=failures
    has_failures = any(c["status"] == "FAIL" for c in checks)
    has_warnings = any(c["status"] == "WARN" for c in checks)
    if has_failures:
        return 2
    if has_warnings:
        return 1
    return 0


def _run_checks() -> list[dict[str, Any]]:
    """Run all health checks."""
    checks = []

    # Python version
    checks.append(_check_python_version())

    # Package dependencies
    checks.extend(_check_dependencies())

    # SQLite
    checks.append(_check_sqlite())

    # Disk space
    checks.append(_check_disk_space())

    # Service registration
    checks.append(_check_service())

    # CLI PATH
    checks.append(_check_cli_path())

    # Provider connectivity
    checks.extend(_check_providers())

    # Ollama/Magnitude
    checks.append(_check_ollama())

    return checks


def _check_python_version() -> dict[str, Any]:
    """Check Python version."""
    version = sys.version_info
    minimum = (3, 14)
    maximum_exclusive = (3, 15)
    detected = (version.major, version.minor)
    version_text = f"{version.major}.{version.minor}.{version.micro}"
    if minimum <= detected < maximum_exclusive:
        return {
            "name": "Python version",
            "status": "OK",
            "details": f"{version_text} (supported: >= 3.14, < 3.15)",
        }
    return {
        "name": "Python version",
        "status": "FAIL",
        "details": f"{version_text} (requires Python >= 3.14 and < 3.15)",
    }


def _check_dependencies() -> list[dict[str, Any]]:
    """Check package dependencies from pyproject.toml."""
    checks = []
    required_packages = [
        ("fastapi", "fastapi"),
        ("pydantic", "pydantic"),
        ("google-genai", "google.genai"),
        ("uvicorn", "uvicorn"),
        ("rich", "rich"),
    ]
    for dist_name, import_name in required_packages:
        try:
            __import__(import_name)
            checks.append({
                "name": f"Package: {dist_name}",
                "status": "OK",
                "details": "Installed",
            })
        except ImportError:
            checks.append({
                "name": f"Package: {dist_name}",
                "status": "FAIL",
                "details": "Not installed",
            })
    return checks


def _check_sqlite() -> dict[str, Any]:
    """Check SQLite availability and database integrity."""
    try:
        import sqlite3
        # Check if we can create a connection
        conn = sqlite3.connect(":memory:")
        conn.execute("PRAGMA integrity_check")
        conn.close()
        return {
            "name": "SQLite",
            "status": "OK",
            "details": f"SQLite {sqlite3.sqlite_version} available",
        }
    except Exception as e:
        return {
            "name": "SQLite",
            "status": "FAIL",
            "details": str(e),
        }


def _check_disk_space() -> dict[str, Any]:
    """Check disk space at ELARA's configured persistent data location."""
    try:
        data_dir = get_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        stat = shutil.disk_usage(data_dir)
        free_gb = stat.free / (1024**3)
        if free_gb >= 1:
            return {
                "name": "Disk space",
                "status": "OK",
                "details": f"{free_gb:.1f} GB free at {data_dir}",
            }
        elif free_gb >= 0.5:
            return {
                "name": "Disk space",
                "status": "WARN",
                "details": f"{free_gb:.1f} GB free (low)",
            }
        return {
            "name": "Disk space",
            "status": "FAIL",
            "details": f"{free_gb:.1f} GB free (critical)",
        }
    except Exception as e:
        return {
            "name": "Disk space",
            "status": "WARN",
            "details": f"Could not check: {e}",
        }


def _check_service() -> dict[str, Any]:
    """Check service registration."""
    # Check systemd user service
    try:
        result = subprocess.run(
            ["systemctl", "--user", "is-enabled", "elara-server"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return {
                "name": "Service (systemd)",
                "status": "OK",
                "details": "elara-server.service enabled",
            }
    except FileNotFoundError:
        pass

    return {
        "name": "Service",
        "status": "WARN",
        "details": "No service registered (systemd not found or service not enabled)",
    }


def _check_cli_path() -> dict[str, Any]:
    """Check if elara CLI is on PATH."""
    path = shutil.which("elara")
    if path:
        return {
            "name": "CLI PATH",
            "status": "OK",
            "details": f"elara found at {path}",
        }
    return {
        "name": "CLI PATH",
        "status": "WARN",
        "details": "elara not on PATH",
    }


def _check_providers() -> list[dict[str, Any]]:
    """Check provider connectivity."""
    checks = []
    # TODO: Implement actual provider ping
    checks.append({
        "name": "Provider: Gemini",
        "status": "WARN",
        "details": "Not checked (placeholder)",
    })
    checks.append({
        "name": "Provider: Ollama",
        "status": "WARN",
        "details": "Not checked (placeholder)",
    })
    return checks


def _check_ollama() -> dict[str, Any]:
    """Check Ollama/Magnitude."""
    try:
        result = subprocess.run(
            ["ollama", "list"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            return {
                "name": "Ollama",
                "status": "OK",
                "details": "Ollama running",
            }
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return {
        "name": "Ollama",
        "status": "WARN",
        "details": "Ollama not running or not installed",
    }


def _print_checks_pretty(checks: list[dict[str, Any]]) -> None:
    """Print checks in a table."""
    rows = []
    for check in checks:
        status = check["status"]
        if status == "OK":
            status_str = "[green]OK[/green]"
        elif status == "WARN":
            status_str = "[yellow]WARN[/yellow]"
        else:
            status_str = "[red]FAIL[/red]"
        rows.append([check["name"], status_str, check["details"]])
    print_table(["Check", "Status", "Details"], rows, "ELARA Health Checks")


def _run_fixes(checks: list[dict[str, Any]]) -> None:
    """Auto-fix issues where possible."""
    print_info("Running auto-fixes...")
    for check in checks:
        if check["status"] == "FAIL":
            name = check["name"]
            if name.startswith("Package:"):
                pkg = name.split(": ")[1]
                print_info(f"Would install {pkg} (not implemented)")
            elif name == "CLI PATH":
                print_info("Would add elara to PATH (not implemented)")
            elif name == "Service":
                print_info("Would register service (not implemented)")
    print_success("Auto-fix complete (placeholder)")


def print_info(message: str) -> None:
    from elara.cli.formatters import console
    console.print(f"[blue]ℹ[/blue] {message}")
