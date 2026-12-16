"""Status command implementation."""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path
from typing import Any

from elara.cli import lifecycle
from elara.cli.formatters import print_json, print_table
from elara.cli.formatters import console, print_success, print_error, print_info
from elara.paths import get_data_dir


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    pass


def _get_server_status() -> dict[str, Any]:
    """Report the process recorded by the lifecycle manager."""
    existing_pid = lifecycle.read_pid_file()
    host = os.environ.get("ELARA_HOST", lifecycle.DEFAULT_HOST)
    try:
        port = int(os.environ.get("ELARA_PORT", lifecycle.DEFAULT_PORT))
    except (TypeError, ValueError):
        port = int(lifecycle.DEFAULT_PORT)

    if existing_pid is None or not lifecycle.is_server_running(existing_pid):
        return {
            "running": False,
            "pid": None,
            "uptime": None,
            "host": host,
            "port": port,
        }

    # /proc is Linux-specific. On Windows and macOS report unknown rather
    # than presenting a fabricated uptime.
    uptime_str = "unknown"
    if os.name == "posix" and Path(f"/proc/{existing_pid}/stat").exists():
        try:
            stat = Path(f"/proc/{existing_pid}/stat").read_text().split()
            starttime = int(stat[21])
            clk_tck = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
            uptime_seconds = float(Path("/proc/uptime").read_text().split()[0])
            process_uptime = max(0.0, uptime_seconds - starttime / clk_tck)
            hours = int(process_uptime // 3600)
            minutes = int((process_uptime % 3600) // 60)
            uptime_str = f"{hours}h {minutes}m" if hours else f"{minutes}m"
        except (OSError, ValueError, IndexError, KeyError, TypeError):
            pass

    return {
        "running": True,
        "pid": existing_pid,
        "uptime": uptime_str,
        "host": host,
        "port": port,
    }


def _get_database_status() -> dict[str, Any]:
    """Inspect the SQLite files actually used under ELARA's data directory."""
    data_dir = get_data_dir()
    database_names = ("auth_users.db", "sessions.db", "tasks.db")
    databases: dict[str, dict[str, Any]] = {}
    total_size = 0

    for name in database_names:
        path = data_dir / name
        exists = path.is_file()
        size = path.stat().st_size if exists else 0
        total_size += size
        databases[name] = {
            "status": "ok" if exists else "not_initialized",
            "path": str(path),
            "size_mb": round(size / (1024 * 1024), 1),
        }

    existing = [item for item in databases.values() if item["status"] == "ok"]
    return {
        "status": "ok" if existing else "not_initialized",
        "path": str(data_dir),
        "size_mb": round(total_size / (1024 * 1024), 1),
        "databases": databases,
    }


def _get_disk_status() -> dict[str, Any]:
    """Get disk usage for ELARA's persistent data directory."""
    try:
        usage = shutil.disk_usage(get_data_dir())
        free_gb = usage.free / (1024**3)
        total_gb = usage.total / (1024**3)
        return {"free_gb": round(free_gb, 1), "total_gb": round(total_gb, 1)}
    except OSError:
        return {"free_gb": 0, "total_gb": 0}


def run(args: argparse.Namespace) -> int:
    """Run the status command."""
    server = _get_server_status()
    database = _get_database_status()
    disk = _get_disk_status()

    # Do not claim that agents, tools, or provider connections are healthy
    # until those values are queried from their real runtime services.
    status_data = {
        "server": server,
        "database": database,
        "agents": {"status": "not_reported"},
        "tools": {"status": "not_reported"},
        "providers": {"status": "not_reported"},
        "disk": disk,
        "last_update_check": "not_available",
    }

    if args.json:
        print_json(status_data)
    else:
        _print_status_pretty(status_data)

    return 0 if server["running"] else 2


def _print_status_pretty(data: dict[str, Any]) -> None:
    """Print a human-readable status without inventing health metrics."""
    server = data["server"]
    if server["running"]:
        print_success(
            f"Server: RUNNING (PID {server['pid']}, uptime {server['uptime']})"
        )
    else:
        print_error("Server: STOPPED")

    print_info(f"Address: {server['host']}:{server['port']}")

    database = data["database"]
    if database["status"] == "ok":
        print_success(
            f"Persistent data: OK ({database['size_mb']} MB at {database['path']})"
        )
    else:
        print_info(f"Persistent data: not initialized ({database['path']})")

    rows = []
    for name, info in database["databases"].items():
        rows.append([name, info["status"], f"{info['size_mb']} MB"])
    print_table(["Database", "Status", "Size"], rows, "ELARA Databases")

    disk = data["disk"]
    print_info(f"Disk: {disk['free_gb']} GB free of {disk['total_gb']} GB")
    print_info("Agents, tools, and provider connectivity: not queried")
    print_info(f"Last update check: {data['last_update_check']}")
