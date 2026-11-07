"""Status command implementation."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

from elara.cli import lifecycle
from elara.cli.formatters import print_json, print_table
from elara.cli.formatters import console, print_success, print_error, print_info


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    # Arguments already added in main.py
    pass


def _get_server_status() -> dict[str, Any]:
    """Get actual server status from PID file and process."""
    pid_file = lifecycle.get_pid_file()
    existing_pid = lifecycle.read_pid_file()

    if existing_pid is None or not lifecycle.is_server_running(existing_pid):
        return {"running": False, "pid": None, "uptime": None, "host": "127.0.0.1", "port": 8001}

    # Process is running, calculate uptime
    try:
        with open(f"/proc/{existing_pid}/stat", "r") as f:
            stat = f.read().split()
        # stat[21] is starttime (in clock ticks)
        starttime = int(stat[21])
        # Get clock ticks per second
        clk_tck = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        # Current uptime in seconds
        with open("/proc/uptime", "r") as f:
            uptime_seconds = float(f.read().split()[0])
        process_start_seconds = starttime / clk_tck
        process_uptime = uptime_seconds - process_start_seconds

        hours = int(process_uptime // 3600)
        minutes = int((process_uptime % 3600) // 60)
        uptime_str = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"
    except Exception:
        uptime_str = "unknown"

    return {"running": True, "pid": existing_pid, "uptime": uptime_str, "host": "127.0.0.1", "port": 8001}


def _get_database_status() -> dict[str, Any]:
    """Check database status."""
    # Use XDG data dir
    xdg_data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    db_path = xdg_data / "elara" / "data" / "elara.db"

    if db_path.exists():
        size_mb = db_path.stat().st_size / (1024 * 1024)
        return {"status": "ok", "path": str(db_path), "size_mb": round(size_mb, 1)}
    else:
        return {"status": "not_found", "path": str(db_path), "size_mb": 0}


def _get_disk_status() -> dict[str, Any]:
    """Get disk usage for home directory."""
    try:
        stat = os.statvfs(Path.home())
        free_gb = (stat.f_bavail * stat.f_frsize) / (1024**3)
        total_gb = (stat.f_blocks * stat.f_frsize) / (1024**3)
        return {"free_gb": round(free_gb, 1), "total_gb": round(total_gb, 1)}
    except Exception:
        return {"free_gb": 0, "total_gb": 0}


def run(args: argparse.Namespace) -> int:
    """Run the status command."""
    server = _get_server_status()
    database = _get_database_status()
    disk = _get_disk_status()

    # For agents/tools/providers, we'd need to query the running server
    # For now, return basic info
    status_data = {
        "server": server,
        "database": database,
        "agents": {
            "active": 0 if not server["running"] else 1,
            "total": 1,
            "list": [
                {"name": "server", "status": "running" if server["running"] else "stopped", "health": 100}
            ],
        },
        "tools": {"enabled": 0, "disabled": 0, "total": 0},
        "providers": {},
        "disk": disk,
        "last_update_check": "never",
    }

    if args.json:
        print_json(status_data)
    else:
        _print_status_pretty(status_data)

    # Exit code based on health
    if not server["running"]:
        return 2
    if database["status"] != "ok":
        return 2
    return 0


def _print_status_pretty(data: dict[str, Any]) -> None:
    """Print status in a human-readable format."""
    server = data["server"]
    if server["running"]:
        print_success(f"Server: RUNNING (PID {server['pid']}, uptime {server['uptime']})")
    else:
        print_error("Server: STOPPED")

    db = data["database"]
    if db["status"] == "ok":
        print_success(f"Database: OK ({db['size_mb']} MB at {db['path']})")
    else:
        print_error(f"Database: {db['status'].upper()} ({db['path']})")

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