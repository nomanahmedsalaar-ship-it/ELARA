"""ELARA CLI main entry point."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from elara.cli.commands import (
    agents_cmd,
    config_cmd,
    doctor_cmd,
    repair_cmd,
    rollback_cmd,
    status_cmd,
    tools_cmd,
    uninstall_cmd,
    update_cmd,
    admin_cmd,
)
from elara.cli.exceptions import CLIError
from elara.cli.formatters import console, print_error


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog="elara",
        description="ELARA - Personal AI Operating Layer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Commands:
  status       Show server and service status
  doctor       Run dependency and system health checks
  tools        List, enable, disable tools
  agents       List, start, stop agents
  config       Get/set configuration
  update       Check and apply updates
  rollback     Roll back to previous version
  repair       Diagnose and fix installation issues
  uninstall    Remove ELARA
  start        Start the server
  stop         Stop the server
  restart      Restart the server
  logs         Tail server logs
  version      Print version info
  help         Show this help

Examples:
  elara status
  elara doctor --fix
  elara tools list
  elara config get server.port
  elara update --check
  elara rollback
  elara repair --fix
  elara uninstall --keep-data
        """,
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )
    parser.add_argument(
        "--version", action="version", version="elara 0.1.0"
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # status
    status_parser = subparsers.add_parser("status", help="Show server and service status")
    status_parser.add_argument("--json", action="store_true", help="Output as JSON")
    status_cmd.add_arguments(status_parser)

    # doctor
    doctor_parser = subparsers.add_parser("doctor", help="Run dependency and system health checks")
    doctor_parser.add_argument("--fix", action="store_true", help="Auto-fix issues")
    doctor_parser.add_argument("--json", action="store_true", help="Output as JSON")
    doctor_cmd.add_arguments(doctor_parser)

    # tools
    tools_parser = subparsers.add_parser("tools", help="List, enable, disable tools")
    tools_subparsers = tools_parser.add_subparsers(dest="tools_command", required=True)
    tools_list = tools_subparsers.add_parser("list", help="List all tools")
    tools_list.add_argument("--json", action="store_true", help="Output as JSON")
    tools_enable = tools_subparsers.add_parser("enable", help="Enable a tool")
    tools_enable.add_argument("name", help="Tool name")
    tools_disable = tools_subparsers.add_parser("disable", help="Disable a tool")
    tools_disable.add_argument("name", help="Tool name")
    tools_info = tools_subparsers.add_parser("info", help="Show tool details")
    tools_info.add_argument("name", help="Tool name")
    tools_cmd.add_arguments(tools_parser)

    # agents
    agents_parser = subparsers.add_parser("agents", help="List, start, stop agents")
    agents_subparsers = agents_parser.add_subparsers(dest="agents_command", required=True)
    agents_list = agents_subparsers.add_parser("list", help="List all agents")
    agents_list.add_argument("--json", action="store_true", help="Output as JSON")
    agents_start = agents_subparsers.add_parser("start", help="Start an agent")
    agents_start.add_argument("name", help="Agent name")
    agents_stop = agents_subparsers.add_parser("stop", help="Stop an agent")
    agents_stop.add_argument("name", help="Agent name")
    agents_logs = agents_subparsers.add_parser("logs", help="Tail agent logs")
    agents_logs.add_argument("name", help="Agent name")
    agents_logs.add_argument("--follow", "-f", action="store_true", help="Follow logs")
    agents_cmd.add_arguments(agents_parser)

    # config
    config_parser = subparsers.add_parser("config", help="Get/set configuration")
    config_subparsers = config_parser.add_subparsers(dest="config_command", required=True)
    config_get = config_subparsers.add_parser("get", help="Get a config value")
    config_get.add_argument("key", help="Config key (dot notation)")
    config_set = config_subparsers.add_parser("set", help="Set a config value")
    config_set.add_argument("key", help="Config key (dot notation)")
    config_set.add_argument("value", help="Config value")
    config_show = config_subparsers.add_parser("show", help="Show all config (redacted secrets)")
    config_show.add_argument("--json", action="store_true", help="Output as JSON")
    config_reset = config_subparsers.add_parser("reset", help="Reset to defaults")
    config_reset.add_argument("--confirm", action="store_true", help="Confirm reset")
    config_providers = config_subparsers.add_parser("providers", help="Interactive provider setup wizard")
    config_path = config_subparsers.add_parser("path", help="Show config and data directories")
    config_cmd.add_arguments(config_parser)

    # update
    update_parser = subparsers.add_parser("update", help="Check and apply updates")
    update_parser.add_argument("--check", action="store_true", help="Check only, don't install")
    update_parser.add_argument("--channel", choices=["stable", "beta"], help="Switch update channel")
    update_parser.add_argument("--version", help="Install specific version")
    update_cmd.add_arguments(update_parser)

    # rollback
    rollback_parser = subparsers.add_parser("rollback", help="Roll back to previous version")
    rollback_subparsers = rollback_parser.add_subparsers(dest="rollback_command", required=False)
    rollback_to = rollback_subparsers.add_parser("to", help="Roll back to specific version")
    rollback_to.add_argument("version", help="Target version")
    rollback_list = rollback_subparsers.add_parser("list", help="List available rollback targets")
    rollback_list.add_argument("--json", action="store_true", help="Output as JSON")
    rollback_parser.add_argument("--to", help="Roll back to specific version (alternative)")
    rollback_cmd.add_arguments(rollback_parser)

    # repair
    repair_parser = subparsers.add_parser("repair", help="Diagnose and fix installation issues")
    repair_parser.add_argument("--fix", action="store_true", help="Auto-apply all safe fixes")
    repair_cmd.add_arguments(repair_parser)

    # uninstall
    uninstall_parser = subparsers.add_parser("uninstall", help="Remove ELARA")
    uninstall_parser.add_argument("--force", action="store_true", help="Non-interactive, remove everything")
    uninstall_parser.add_argument("--keep-data", action="store_true", help="Preserve user data")
    uninstall_parser.add_argument("--keep-config", action="store_true", help="Preserve user config")
    uninstall_cmd.add_arguments(uninstall_parser)

    # admin bootstrap (first-run only)
    admin_parser = subparsers.add_parser(
        "admin", help="Admin bootstrap — create the first admin (first run)"
    )
    admin_sub = admin_parser.add_subparsers(dest="admin_command", required=True)
    admin_create = admin_sub.add_parser(
        "create", help="Create the first admin (bootstrap)"
    )
    admin_cmd.add_arguments(admin_create)

    # start/stop/restart
    subparsers.add_parser("start", help="Start the server")
    subparsers.add_parser("stop", help="Stop the server")
    subparsers.add_parser("restart", help="Restart the server")

    # logs
    logs_parser = subparsers.add_parser("logs", help="Tail server logs")
    logs_parser.add_argument("--follow", "-f", action="store_true", help="Follow logs")
    logs_parser.add_argument("--agent", help="Tail specific agent logs")

    # version
    subparsers.add_parser("version", help="Print version info")

    return parser


def main(args: list[str] | None = None) -> int:
    """Main entry point."""
    parser = create_parser()
    parsed = parser.parse_args(args)

    try:
        # Route to command handler
        if parsed.command == "status":
            return status_cmd.run(parsed)
        elif parsed.command == "doctor":
            return doctor_cmd.run(parsed)
        elif parsed.command == "tools":
            return tools_cmd.run(parsed)
        elif parsed.command == "agents":
            return agents_cmd.run(parsed)
        elif parsed.command == "config":
            return config_cmd.run(parsed)
        elif parsed.command == "update":
            return update_cmd.run(parsed)
        elif parsed.command == "rollback":
            return rollback_cmd.run(parsed)
        elif parsed.command == "repair":
            return repair_cmd.run(parsed)
        elif parsed.command == "uninstall":
            return uninstall_cmd.run(parsed)
        elif parsed.command == "start":
            return _run_start(parsed)
        elif parsed.command == "stop":
            return _run_stop(parsed)
        elif parsed.command == "restart":
            return _run_restart(parsed)
        elif parsed.command == "logs":
            return _run_logs(parsed)
        elif parsed.command == "admin":
            return admin_cmd.run(parsed)
        elif parsed.command == "version":
            return _run_version(parsed)
        else:
            parser.print_help()
            return 1
    except CLIError as e:
        print_error(str(e))
        return e.exit_code
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted[/yellow]")
        return 130
    except Exception as e:
        if parsed.verbose:
            console.print_exception()
        print_error(f"Unexpected error: {e}")
        return 1


def _run_start(args: argparse.Namespace) -> int:
    """Start the server in the background with lifecycle management."""
    from elara.cli import lifecycle
    from elara.cli.formatters import print_error

    try:
        lifecycle.Server().start()
    except lifecycle.ServerAlreadyRunning as exc:
        print_error(f"Server is already running (PID {exc.pid})")
        return 1
    except lifecycle.ServerError as exc:
        print_error(str(exc))
        return 1
    return 0


def _run_stop(args: argparse.Namespace) -> int:
    """Stop the running server."""
    from elara.cli import lifecycle
    from elara.cli.formatters import print_error

    try:
        lifecycle.Server().stop()
    except lifecycle.ServerNotRunning as exc:
        print_error(str(exc))
        return 1
    except lifecycle.ServerError as exc:
        print_error(str(exc))
        return 1
    return 0


def _run_restart(args: argparse.Namespace) -> int:
    """Restart the server: stop, then start."""
    from elara.cli import lifecycle
    from elara.cli.formatters import print_error

    try:
        lifecycle.Server().restart()
    except lifecycle.ServerAlreadyRunning as exc:
        print_error(f"Restart blocked: server is already running (PID {exc.pid})")
        return 1
    except lifecycle.ServerError as exc:
        print_error(str(exc))
        return 1
    return 0


def _run_logs(args: argparse.Namespace) -> int:
    """Tail server logs."""
    from elara.cli.formatters import print_info
    if args.agent:
        print_info(f"Tailing agent logs for {args.agent}...")
    else:
        print_info("Tailing server logs...")
    # TODO: Implement actual log tailing
    print_info("Log tailing not yet implemented (placeholder)")
    return 0


def _run_version(args: argparse.Namespace) -> int:
    """Print version info."""
    from elara.cli.formatters import print_key_value_pairs
    info = {
        "version": "0.1.0",
        "profile": "full",
        "install_path": "/opt/elara/current",
        "python": "3.14.0",
        "os": "Linux",
        "uptime": "N/A",
    }
    print_key_value_pairs(info, "ELARA Version Info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
