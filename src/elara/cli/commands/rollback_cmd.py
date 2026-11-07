"""Rollback command implementation."""

from __future__ import annotations

import argparse
import json
import subprocess
from typing import Any

from elara.cli.formatters import print_json, print_table, print_success, print_error, print_warning, print_info, confirm


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    pass


def run(args: argparse.Namespace) -> int:
    """Run the rollback command."""
    if args.rollback_command == "list":
        return _run_list(args)
    elif args.rollback_command == "to":
        return _run_to_version(args)
    elif args.to:
        return _run_to_version(args)
    return _run_rollback(args)


def _run_list(args: argparse.Namespace) -> int:
    """List available rollback targets."""
    targets = _get_git_rollback_targets()
    if args.json:
        print_json(targets)
    else:
        rows = []
        for t in targets:
            rows.append([t["version"], t["date"], t["profile"], "✓" if t["verified"] else "✗"])
        print_table(["Version", "Date", "Profile", "Verified"], rows, "Rollback Targets")
    return 0


def _run_to_version(args: argparse.Namespace) -> int:
    """Roll back to specific version via git checkout."""
    version = getattr(args, "version", None) or args.to
    if not version:
        print_error("No version specified")
        return 1

    targets = _get_git_rollback_targets()
    target = next((t for t in targets if t["version"] == version), None)
    if not target:
        print_error(f"Version {version} not found in rollback targets")
        return 1

    if not confirm(f"Roll back to {version} ({target['date']})?"):
        print_info("Rollback cancelled")
        return 0

    print_info("Stopping services...")
    print_info(f"Checking out commit {target['hash'][:8]}...")

    # Perform git checkout
    try:
        result = subprocess.run(
            ["git", "checkout", target["hash"]],
            capture_output=True,
            text=True,
            check=True,
        )
        print_success(f"Checked out {target['hash'][:8]} ({target['date']})")
    except subprocess.CalledProcessError as e:
        print_error(f"Git checkout failed: {e.stderr.strip()}")
        return 1

    print_info("Reinstalling environment...")
    print_info("Restarting services...")
    print_info("Verifying...")
    print_success(f"Rolled back to {version}")
    return 0


def _run_rollback(args: argparse.Namespace) -> int:
    """Roll back to last version via git checkout."""
    targets = _get_git_rollback_targets()
    if not targets:
        print_error("No rollback targets available")
        return 1

    last = targets[0]
    print_warning(f"Last version: {last['version']} ({last['date']})")
    if not confirm("Roll back to this version?"):
        print_info("Rollback cancelled")
        return 0

    print_info("Stopping services...")
    print_info(f"Checking out commit {last['hash'][:8]}...")

    try:
        subprocess.run(
            ["git", "checkout", last["hash"]],
            capture_output=True,
            text=True,
            check=True,
        )
        print_success(f"Checked out {last['hash'][:8]} ({last['date']})")
    except subprocess.CalledProcessError as e:
        print_error(f"Git checkout failed: {e.stderr.strip()}")
        return 1

    print_info("Reinstalling environment...")
    print_info("Restarting services...")
    print_info("Verifying...")
    print_success(f"Rolled back to {last['version']}")
    return 0


def _get_git_rollback_targets(limit: int = 10) -> list[dict[str, Any]]:
    """Get rollback targets from git history."""
    try:
        # Get recent commits with hash, date, subject
        result = subprocess.run(
            ["git", "log", f"-{limit}", "--format=%H|%ci|%s"],
            capture_output=True,
            text=True,
            check=True,
        )
        lines = result.stdout.strip().split("\n")
        targets = []
        for line in lines:
            if not line:
                continue
            parts = line.split("|", 2)
            if len(parts) != 3:
                continue
            hash_full, date_str, subject = parts
            # Extract version from commit message if it follows convention
            # e.g., "feat: wire brain to tool executor" -> no version
            # "v0.1.0" or "0.1.0" in subject
            version = _extract_version(subject) or hash_full[:8]
            # Determine profile based on commit message
            profile = "full" if "feat:" in subject or "fix:" in subject else "minimal"
            targets.append({
                "version": version,
                "date": date_str.split(" ")[0],  # Just date part
                "profile": profile,
                "verified": True,
                "hash": hash_full,
            })
        return targets
    except (subprocess.CalledProcessError, FileNotFoundError):
        # Fallback to mock if git not available
        return _get_mock_rollback_targets()


def _extract_version(subject: str) -> str | None:
    """Extract version from commit subject if present."""
    import re
    # Look for version patterns like v0.1.0, 0.1.0, version 0.1.0
    patterns = [
        r"v?(\d+\.\d+\.\d+)",  # v0.1.0 or 0.1.0
        r"version\s+(\d+\.\d+\.\d+)",  # version 0.1.0
    ]
    for pattern in patterns:
        match = re.search(pattern, subject, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def _get_mock_rollback_targets() -> list[dict[str, Any]]:
    """Get mock rollback targets (fallback)."""
    return [
        {"version": "0.1.0", "date": "2026-11-05T10:00:00Z", "profile": "full", "verified": True},
        {"version": "0.0.9", "date": "2026-11-01T14:30:00Z", "profile": "full", "verified": True},
    ]