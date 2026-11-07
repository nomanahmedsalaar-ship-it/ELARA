"""Status command implementation."""

from __future__ import annotations

import argparse
import json
from typing import Any

from elara.cli.formatters import print_json, print_key_value_pairs, print_table


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    # Arguments already added in main.py
    pass


def run(args: argparse.Namespace) -> int:
    """Run the status command."""
    # TODO: Implement actual status checking
    # For now, return mock data
    status_data = {
        "server": {
            "running": True,
            "pid": 12345,
            "uptime": "2h 34m",
            "host": "127.0.0.1",
            "port": 8001,
        },
        "database": {
            "status": "ok",
            "path": "/home/user/.local/share/elara/data/elara.db",
            "size_mb": 12.5,
        },
        "agents": {
            "active": 2,
            "total": 3,
            "list": [
                {"name": "calculator", "status": "idle", "health": 100},
                {"name": "computer", "status": "running", "health": 95},
                {"name": "researcher", "status": "dormant", "health": 0},
            ],
        },
        "tools": {
            "enabled": 42,
            "disabled": 3,
            "total": 45,
        },
        "providers": {
            "gemini": {"configured": True, "connected": True},
            "ollama": {"configured": False, "connected": False},
        },
        "disk": {
            "free_gb": 45.2,
            "total_gb": 256,
        },
        "last_update_check": "2026-11-07T10:30:00Z",
    }

    if args.json:
        print_json(status_data)
    else:
        _print_status_pretty(status_data)

    # Exit code based on health
    if not status_data["server"]["running"]:
        return 2
    if status_data["database"]["status"] != "ok":
        return 2
    return 0


def _print_status_pretty(data: dict[str, Any]) -> None:
    """Print status in a human-readable format."""
    from elara.cli.formatters import console, print_success, print_error, print_warning

    server = data["server"]
    if server["running"]:
        print_success(f"Server: RUNNING (PID {server['pid']}, uptime {server['uptime']})")
    else:
        print_error("Server: STOPPED")

    db = data["database"]
    if db["status"] == "ok":
        print_success(f"Database: OK ({db['size_mb']} MB at {db['path']})")
    else:
        print_error(f"Database: {db['status'].upper()}")

    agents = data["agents"]
    print_info(f"Agents: {agents['active']}/{agents['total']} active")
    rows = []
    for agent in agents["list"]:
        status_color = "green" if agent["status"] == "idle" else "yellow" if agent["status"] == "running" else "dim"
        rows.append([
            agent["name"],
            f"[{status_color}]{agent['status']}[/{status_color}]",
            f"{agent['health']}%",
        ])
    print_table(["Name", "Status", "Health"], rows, "Agents")

    tools = data["tools"]
    print_info(f"Tools: {tools['enabled']} enabled, {tools['disabled']} disabled ({tools['total']} total)")

    print_info("Providers:")
    for name, info in data["providers"].items():
        configured = "✓" if info["configured"] else "✗"
        connected = "✓" if info["connected"] else "✗"
        print_info(f"  {name}: configured={configured} connected={connected}")

    disk = data["disk"]
    print_info(f"Disk: {disk['free_gb']} GB free of {disk['total_gb']} GB")

    print_info(f"Last update check: {data['last_update_check']}")


def print_info(message: str) -> None:
    from elara.cli.formatters import console
    console.print(f"[blue]ℹ[/blue] {message}")