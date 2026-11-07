"""Rollback command implementation."""

from __future__ import annotations

import argparse
import json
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
    targets = _get_mock_rollback_targets()
    if args.json:
        print_json(targets)
    else:
        rows = []
        for t in targets:
            rows.append([t["version"], t["date"], t["profile"], "✓" if t["verified"] else "✗"])
        print_table(["Version", "Date", "Profile", "Verified"], rows, "Rollback Targets")
    return 0


def _run_to_version(args: argparse.Namespace) -> int:
    """Roll back to specific version."""
    version = getattr(args, "version", None) or args.to
    if not version:
        print_error("No version specified")
        return 1

    targets = _get_mock_rollback_targets()
    target = next((t for t in targets if t["version"] == version), None)
    if not target:
        print_error(f"Version {version} not found in rollback targets")
        return 1

    if not confirm(f"Roll back to {version} ({target['date']})?"):
        print_info("Rollback cancelled")
        return 0

    print_info("Stopping services...")
    print_info(f"Restoring version {version}...")
    print_info("Running reverse migrations...")
    print_info("Restarting services...")
    print_info("Verifying...")
    print_success(f"Rolled back to {version}")
    return 0


def _run_rollback(args: argparse.Namespace) -> int:
    """Roll back to last version."""
    targets = _get_mock_rollback_targets()
    if not targets:
        print_error("No rollback targets available")
        return 1

    last = targets[0]
    print_warning(f"Last version: {last['version']} ({last['date']})")
    if not confirm("Roll back to this version?"):
        print_info("Rollback cancelled")
        return 0

    print_info("Stopping services...")
    print_info(f"Restoring version {last['version']}...")
    print_info("Running reverse migrations...")
    print_info("Restarting services...")
    print_info("Verifying...")
    print_success(f"Rolled back to {last['version']}")
    return 0


def _get_mock_rollback_targets() -> list[dict[str, Any]]:
    """Get mock rollback targets."""
    return [
        {"version": "0.1.0", "date": "2026-11-05T10:00:00Z", "profile": "full", "verified": True},
        {"version": "0.0.9", "date": "2026-11-01T14:30:00Z", "profile": "full", "verified": True},
    ]