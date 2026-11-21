"""ELARA CLI: onboard command — launch and manage the first-run wizard."""

from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path
from typing import Any

import requests

from elara.cli.exceptions import CLIError
from elara.cli.formatters import console, print_error, print_info, print_key_value_pairs, print_success


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add arguments for the onboard command."""
    subparsers = parser.add_subparsers(dest="onboard_command", required=True)

    # open - open the wizard in browser
    open_parser = subparsers.add_parser("open", help="Open the onboarding wizard in browser")
    open_parser.add_argument(
        "--host", default="127.0.0.1", help="Server host (default: 127.0.0.1)"
    )
    open_parser.add_argument(
        "--port", type=int, default=8000, help="Server port (default: 8000)"
    )

    # status - show onboarding status
    status_parser = subparsers.add_parser("status", help="Show onboarding status")
    status_parser.add_argument(
        "--json", action="store_true", help="Output as JSON"
    )

    # reset - reset onboarding state
    reset_parser = subparsers.add_parser("reset", help="Reset onboarding to fresh state")
    reset_parser.add_argument(
        "--confirm", action="store_true", help="Confirm reset (required)"
    )

    # url - just print the wizard URL
    subparsers.add_parser("url", help="Print the onboarding wizard URL")


def _get_wizard_url(host: str, port: int) -> str:
    return f"http://{host}:{port}/onboarding/"


def _check_server(host: str, port: int) -> bool:
    """Check if the ELARA server is running."""
    try:
        r = requests.get(f"http://{host}:{port}/health", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def _ensure_server_running(host: str, port: int) -> None:
    """Ensure the server is running, try to start if not."""
    if _check_server(host, port):
        return

    print_info("Server not running. Attempting to start...")
    try:
        from elara.cli import lifecycle
        lifecycle.Server().start()
        import time
        for _ in range(10):
            time.sleep(0.5)
            if _check_server(host, port):
                print_success("Server started")
                return
        raise CLIError("Server failed to start in time")
    except Exception as e:
        raise CLIError(f"Could not start server: {e}")


def run_onboard_open(args: argparse.Namespace) -> int:
    """Open the onboarding wizard in the default browser."""
    host = args.host
    port = args.port
    url = _get_wizard_url(host, port)

    _ensure_server_running(host, port)

    print_info(f"Opening onboarding wizard: {url}")
    try:
        webbrowser.open(url)
        print_success("Wizard opened in browser")
    except Exception as e:
        print_error(f"Could not open browser: {e}")
        print_info(f"Manually open: {url}")
    return 0


def run_onboard_status(args: argparse.Namespace) -> int:
    """Show onboarding status."""
    # Try to fetch from running server
    host = os.environ.get("ELARA_HOST", "127.0.0.1")
    port = int(os.environ.get("ELARA_PORT", "8000"))

    if _check_server(host, port):
        try:
            r = requests.get(f"http://{host}:{port}/onboarding/check_ready", timeout=5)
            if r.status_code == 200:
                data = r.json()
                if args.json:
                    console.print_json(data=data)
                else:
                    _print_status_human(data)
                return 0
        except Exception as e:
            print_error(f"Could not fetch status from server: {e}")

    # Fallback to local state file
    from elara.api.onboarding_consolidated import _load_state, _why_not_ready
    state = _load_state()
    if args.json:
        console.print_json(data=state)
    else:
        _print_status_human(state)
    return 0


def _print_status_human(data: dict[str, Any]) -> None:
    """Print onboarding status in human-readable format."""
    if data.get("ready") or data.get("completed"):
        print_success("Onboarding complete ✓")
        if data.get("first_admin", {}).get("email"):
            print_key_value_pairs({
                "First admin": data["first_admin"]["email"],
                "Role": data["first_admin"].get("role", "admin"),
            }, "Admin Account")
        if data.get("completed_at"):
            print_key_value_pairs({
                "Completed": data["completed_at"],
            }, "Timeline")
    else:
        print_info("Onboarding in progress / not started")
        print_key_value_pairs({
            "Current step": data.get("current_step", "welcome"),
            "Why not ready": data.get("why_not_ready", "setup incomplete"),
        }, "Status")

    if data.get("steps"):
        steps = data["steps"]
        completed = sum(1 for v in steps.values() if v)
        total = len(steps)
        print_key_value_pairs({
            "Progress": f"{completed}/{total} steps",
        }, "Steps")
        for step, done in steps.items():
            status = "✓" if done else "○"
            console.print(f"  {status} {step}")


def run_onboard_reset(args: argparse.Namespace) -> int:
    """Reset onboarding state."""
    if not args.confirm:
        print_error("Reset requires --confirm flag")
        return 1

    host = os.environ.get("ELARA_HOST", "127.0.0.1")
    port = int(os.environ.get("ELARA_PORT", "8000"))

    if _check_server(host, port):
        try:
            r = requests.post(
                f"http://{host}:{port}/onboarding/reset",
                json={"confirm": True},
                timeout=5
            )
            if r.status_code == 200:
                print_success("Onboarding state reset (via server)")
                return 0
            else:
                print_error(f"Server reset failed: {r.text}")
        except Exception as e:
            print_error(f"Could not reset via server: {e}")

    # Fallback to local reset
    from elara.api.onboarding_consolidated import _fresh_state, _save_state
    _save_state(_fresh_state())
    print_success("Onboarding state reset (local)")
    return 0


def run_onboard_url(args: argparse.Namespace) -> int:
    """Print the onboarding wizard URL."""
    host = os.environ.get("ELARA_HOST", "127.0.0.1")
    port = int(os.environ.get("ELARA_PORT", "8000"))
    url = _get_wizard_url(host, port)
    console.print(url)
    return 0


def run(args: argparse.Namespace) -> int:
    """Route to the appropriate subcommand handler."""
    cmd = args.onboard_command
    if cmd == "open":
        return run_onboard_open(args)
    elif cmd == "status":
        return run_onboard_status(args)
    elif cmd == "reset":
        return run_onboard_reset(args)
    elif cmd == "url":
        return run_onboard_url(args)
    else:
        print_error(f"Unknown onboard command: {cmd}")
        return 1