"""Rollback command implementation.

Rollback remains read-only until ELARA has an isolated version layout,
verified backups, and a tested restore-and-health-check transaction.
"""
from __future__ import annotations

import argparse
import re
import subprocess
from typing import Any

from elara.cli.formatters import print_json, print_table, print_error


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    return None


def run(args: argparse.Namespace) -> int:
    """Run the rollback command without mutating the active installation."""
    if getattr(args, "rollback_command", None) == "list":
        return _run_list(args)
    return _run_rollback(args)


def _run_list(args: argparse.Namespace) -> int:
    """List historical commits as informational candidates, never as verified restores."""
    targets = _get_git_rollback_targets()
    if getattr(args, "json", False):
        print_json(targets)
    else:
        rows = [
            [t["version"], t["date"], t["profile"], "not verified"]
            for t in targets
        ]
        print_table(["Commit", "Date", "Profile", "Restore status"], rows, "History (not rollback-ready)")
    return 0


def _run_to_version(args: argparse.Namespace) -> int:
    """Reject rollback until a transactional restore implementation exists."""
    print_error(
        "Rollback is not available yet. No checkout, service stop, or file changes "
        "were performed. A safe restore requires verified backups and post-restore "
        "health checks."
    )
    return 1


def _run_rollback(args: argparse.Namespace) -> int:
    """Reject rollback until a transactional restore implementation exists."""
    return _run_to_version(args)


def _get_git_rollback_targets(limit: int = 10) -> list[dict[str, Any]]:
    """Return recent commits as history only; Git commits are not install snapshots."""
    try:
        result = subprocess.run(
            ["git", "log", f"-{limit}", "--format=%H|%ci|%s"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        return []

    targets: list[dict[str, Any]] = []
    for line in result.stdout.splitlines():
        parts = line.split("|", 2)
        if len(parts) != 3:
            continue
        hash_full, date_str, subject = parts
        targets.append({
            "version": _extract_version(subject) or hash_full[:8],
            "date": date_str.split(" ")[0],
            "profile": "source history",
            "verified": False,
            "hash": hash_full,
        })
    return targets


def _extract_version(subject: str) -> str | None:
    """Extract a release-like version from a commit subject."""
    match = re.search(r"(?<![\\w.])v?(\\d+\\.\\d+\\.\\d+)(?![\\w.])", subject, re.IGNORECASE)
    return match.group(1) if match else None
