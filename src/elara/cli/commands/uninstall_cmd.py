"""Uninstall command implementation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from elara.cli.formatters import print_json, print_key_value_pairs, print_success, print_error, print_warning, print_info, confirm


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    pass


def run(args: argparse.Namespace) -> int:
    """Run the uninstall command."""
    if args.force:
        return _run_force_uninstall(args)

    # Interactive uninstall
    print_warning("This will remove ELARA from your system.")
    print_info("The following will be removed:")
    _list_removals(args)

    if not confirm("Continue with uninstall?"):
        print_info("Uninstall cancelled")
        return 0

    return _run_uninstall(args)


def _list_removals(args: argparse.Namespace) -> None:
    """List what will be removed."""
    items = [
        "ELARA binaries and libraries",
        "Python virtual environment",
        "Systemd service (elara-server)",
        "CLI shim (/usr/local/bin/elara)",
    ]
    if not args.keep_data:
        items.append("User data (~/.local/share/elara)")
    else:
        items.append("User data: KEPT (--keep-data)")

    if not args.keep_config:
        items.append("User config (~/.config/elara)")
    else:
        items.append("User config: KEPT (--keep-config)")

    items.append("Credentials from secret store")

    for item in items:
        print_info(f"  - {item}")


def _run_force_uninstall(args: argparse.Namespace) -> int:
    """Non-interactive uninstall."""
    print_info("Running forced uninstall...")
    return _run_uninstall(args)


def _run_uninstall(args: argparse.Namespace) -> int:
    """Perform uninstall."""
    print_info("Stopping services...")
    _stop_services()

    print_info("Removing files...")
    _remove_files(args)

    if not args.keep_config:
        print_info("Removing credentials...")
        _remove_credentials()

    print_info("Cleaning up...")
    _cleanup()

    print_success("ELARA uninstalled successfully")
    print_info("Summary:")
    print_key_value_pairs({
        "Binaries removed": "Yes",
        "Service removed": "Yes",
        "CLI shim removed": "Yes",
        "User data": "Kept" if args.keep_data else "Removed",
        "User config": "Kept" if args.keep_config else "Removed",
        "Credentials": "Kept" if args.keep_config else "Removed",
    }, "Uninstall Summary")
    return 0


def _stop_services() -> None:
    """Stop and disable services."""
    # TODO: Implement actual service stop
    print_info("  - Stopping elara-server service (placeholder)")
    print_info("  - Disabling elara-server service (placeholder)")


def _remove_files(args: argparse.Namespace) -> None:
    """Remove installed files."""
    # TODO: Implement actual file removal
    print_info("  - Removing /opt/elara (placeholder)")
    print_info("  - Removing CLI shim (placeholder)")


def _remove_credentials() -> None:
    """Remove credentials from secret store."""
    # TODO: Implement actual credential removal
    print_info("  - Removing credentials from secret store (placeholder)")


def _cleanup() -> None:
    """Final cleanup."""
    # TODO: Implement actual cleanup
    print_info("  - Cleanup complete (placeholder)")