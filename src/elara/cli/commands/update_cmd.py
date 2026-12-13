"""Update command implementation.

The updater deliberately fails closed until transactional installation and rollback
are available. Checking published releases is read-only; applying an update is not.
"""

from __future__ import annotations

import argparse
from importlib import metadata

import requests

from elara.cli.formatters import print_error, print_info, print_success, print_warning


RELEASES_URL = "https://api.github.com/repos/nomanahmedsalaar-ship-it/ELARA/releases"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="Check only; do not install")
    group.add_argument(
        "--channel", choices=("stable", "beta"),
        help="Select release channel for a future update (not yet supported)",
    )
    group.add_argument("--version", help="Install a specific release (not yet supported)")


def _current_version() -> str:
    """Return the installed package version from distribution metadata."""
    return metadata.version("elara")


def _latest_release(channel: str) -> str | None:
    """Return the newest published release version for the requested channel."""
    response = requests.get(
        RELEASES_URL,
        params={"per_page": 20},
        headers={"Accept": "application/vnd.github+json"},
        timeout=10,
    )
    response.raise_for_status()
    releases = response.json()
    if not isinstance(releases, list):
        raise ValueError("GitHub returned an unexpected releases response")

    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        if channel == "stable" and release.get("prerelease"):
            continue
        tag = release.get("tag_name")
        if isinstance(tag, str) and tag.strip():
            return tag.strip().removeprefix("v")
    return None


def run(args: argparse.Namespace) -> int:
    """Run the update command without ever reporting an unapplied update as success."""
    if getattr(args, "check", False):
        return _run_check("stable")
    if getattr(args, "channel", None):
        print_error(
            "Changing update channels is not supported yet. No settings were changed."
        )
        return 1
    if getattr(args, "version", None):
        print_error(
            "Installing a selected version is not supported yet. No files were changed."
        )
        return 1
    return _run_update()


def _run_check(channel: str) -> int:
    """Check published GitHub releases without modifying the installation."""
    print_info(f"Checking the {channel} release channel...")
    try:
        current = _current_version()
        latest = _latest_release(channel)
    except (requests.RequestException, ValueError, metadata.PackageNotFoundError) as exc:
        print_error(f"Could not check for updates: {exc}")
        return 1

    if latest is None:
        print_warning("No published release was found for this channel.")
        return 0
    if latest != current:
        print_warning(f"Update available: {current} -> {latest}")
    else:
        print_success(f"ELARA {current} is up to date.")
    return 0


def _run_update() -> int:
    """Fail safely until backup, installation, verification, and rollback are implemented."""
    print_error(
        "Automatic updates are not available yet. No services were stopped and "
        "no files or user data were changed. Update support will be enabled only "
        "after backup, integrity verification, and rollback are implemented."
    )
    return 1
