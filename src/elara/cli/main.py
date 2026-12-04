"""ELARA CLI main entry point."""

from __future__ import annotations

import argparse
import importlib
from importlib import util
import inspect
import json
import os
import subprocess
import sys
import sysconfig
from datetime import datetime
from pathlib import Path
from typing import Any

from elara.cli.commands import (
    agents_cmd,
    admin_cmd,
    config_cmd,
    doctor_cmd,
    guardian_cmd,
    onboard_cmd,
    repair_cmd,
    rollback_cmd,
    status_cmd,
    tools_cmd,
    uninstall_cmd,
    update_cmd,
)
from elara.cli.exceptions import CLIError
from elara.cli.formatters import console, print_error, print_info, print_json, print_key_value_pairs


# Command registry for dynamic discovery
# Each entry: (command_name, module, help_text, subcommands_dict, examples_list)
COMMAND_REGISTRY: dict[str, dict[str, Any]] = {
    "guardian": {
        "module": guardian_cmd,
        "help": "Run the independent security Guardian daemon",
        "description": "Start the fail-closed security decision daemon in the foreground. Stop it with Ctrl+C or SIGTERM.",
        "subcommands": {},
        "examples": [
            "elara guardian",
            "ELARA_SECURITY_SOCKET=/custom/path.sock elara guardian",
        ],
        "arguments": [],
    },
    "status": {
        "module": status_cmd,
        "help": "Show server and service status",
        "description": "Display the current status of the ELARA server, database, agents, tools, providers, and disk usage.",
        "subcommands": {},
        "examples": [
            "elara status",
            "elara status --json",
        ],
        "arguments": ["--json: Output as JSON"],
    },
    "doctor": {
        "module": doctor_cmd,
        "help": "Run dependency and system health checks",
        "description": "Run comprehensive health checks on the ELARA installation including Python version, dependencies, SQLite, disk space, service registration, and provider connectivity.",
        "subcommands": {},
        "examples": [
            "elara doctor",
            "elara doctor --fix",
            "elara doctor --json",
        ],
        "arguments": ["--fix: Auto-fix issues where possible", "--json: Output as JSON"],
    },
    "tools": {
        "module": tools_cmd,
        "help": "List, enable, disable tools",
        "description": "Manage the available tools in ELARA. Tools are capabilities that agents can use.",
        "subcommands": {
            "list": {"help": "List all tools", "description": "List all available tools with their status (enabled/disabled).", "arguments": ["--json: Output as JSON"]},
            "enable": {"help": "Enable a tool", "description": "Enable a previously disabled tool by name.", "arguments": ["name: Tool name to enable"]},
            "disable": {"help": "Disable a tool", "description": "Disable an enabled tool by name.", "arguments": ["name: Tool name to disable"]},
            "info": {"help": "Show tool details", "description": "Show detailed information about a specific tool including parameters.", "arguments": ["name: Tool name to show info for"]},
        },
        "examples": [
            "elara tools list",
            "elara tools list --json",
            "elara tools enable calculator",
            "elara tools disable terminal",
            "elara tools info web_search",
        ],
        "arguments": [],
    },
    "agents": {
        "module": agents_cmd,
        "help": "List, start, stop agents",
        "description": "Manage ELARA agents. Agents are autonomous workers that can execute tasks.",
        "subcommands": {
            "list": {"help": "List all agents", "description": "List all registered agents with their status.", "arguments": ["--json: Output as JSON"]},
            "start": {"help": "Start an agent", "description": "Start a specific agent by name.", "arguments": ["name: Agent name to start"]},
            "stop": {"help": "Stop an agent", "description": "Stop a running agent by name.", "arguments": ["name: Agent name to stop"]},
            "logs": {"help": "Tail agent logs", "description": "Tail logs for a specific agent.", "arguments": ["name: Agent name", "--follow, -f: Follow logs continuously"]},
        },
        "examples": [
            "elara agents list",
            "elara agents start researcher",
            "elara agents stop researcher",
            "elara agents logs researcher --follow",
        ],
        "arguments": [],
    },
    "config": {
        "module": config_cmd,
        "help": "Get/set configuration",
        "description": "Manage ELARA configuration. Supports getting, setting, showing, and resetting configuration values.",
        "subcommands": {
            "get": {"help": "Get a config value", "description": "Get a configuration value using dot notation (e.g., server.port).", "arguments": ["key: Config key in dot notation"]},
            "set": {"help": "Set a config value", "description": "Set a configuration value using dot notation.", "arguments": ["key: Config key in dot notation", "value: Config value to set"]},
            "show": {"help": "Show all config (redacted secrets)", "description": "Display all configuration with secrets redacted.", "arguments": ["--json: Output as JSON"]},
            "reset": {"help": "Reset to defaults", "description": "Reset configuration to default values.", "arguments": ["--confirm: Confirm reset without prompt"]},
            "providers": {"help": "Interactive provider setup wizard", "description": "Launch interactive wizard to configure AI providers.", "arguments": []},
            "path": {"help": "Show config and data directories", "description": "Display the paths to config and data directories.", "arguments": []},
        },
        "examples": [
            "elara config get server.port",
            "elara config set server.port 8080",
            "elara config show",
            "elara config show --json",
            "elara config reset --confirm",
            "elara config providers",
            "elara config path",
        ],
        "arguments": [],
    },
    "update": {
        "module": update_cmd,
        "help": "Check and apply updates",
        "description": "Check for and apply ELARA updates. Supports stable and beta channels.",
        "subcommands": {},
        "examples": [
            "elara update",
            "elara update --check",
            "elara update --channel beta",
            "elara update --version 0.2.0",
        ],
        "arguments": [
            "--check: Check only, don't install",
            "--channel: Switch update channel (stable, beta)",
            "--version: Install specific version",
        ],
    },
    "rollback": {
        "module": rollback_cmd,
        "help": "Roll back to previous version",
        "description": "Roll back ELARA to a previous version. Can list available rollback targets or roll back to a specific version.",
        "subcommands": {
            "to": {"help": "Roll back to specific version", "description": "Roll back to a specific version.", "arguments": ["version: Target version to roll back to"]},
            "list": {"help": "List available rollback targets", "description": "List all available versions that can be rolled back to.", "arguments": ["--json: Output as JSON"]},
        },
        "examples": [
            "elara rollback",
            "elara rollback to 0.1.0",
            "elara rollback list",
            "elara rollback list --json",
        ],
        "arguments": ["--to: Roll back to specific version (alternative to 'to' subcommand)"],
    },
    "repair": {
        "module": repair_cmd,
        "help": "Diagnose and fix installation issues",
        "description": "Diagnose and automatically fix common installation issues.",
        "subcommands": {},
        "examples": [
            "elara repair",
            "elara repair --fix",
        ],
        "arguments": ["--fix: Auto-apply all safe fixes"],
    },
    "uninstall": {
        "module": uninstall_cmd,
        "help": "Remove ELARA",
        "description": "Remove ELARA from the system. Can preserve user data and configuration.",
        "subcommands": {},
        "examples": [
            "elara uninstall",
            "elara uninstall --force",
            "elara uninstall --keep-data",
            "elara uninstall --keep-config",
        ],
        "arguments": [
            "--force: Non-interactive, remove everything",
            "--keep-data: Preserve user data",
            "--keep-config: Preserve user config",
        ],
    },
    "admin": {
        "module": admin_cmd,
        "help": "Admin bootstrap — create the first admin (first run)",
        "description": "Administrative commands for initial bootstrap. Only available on first run.",
        "subcommands": {
            "create": {"help": "Create the first admin (bootstrap)", "description": "Create the first admin user during initial setup.", "arguments": []},
        },
        "examples": [
            "elara admin create",
        ],
        "arguments": [],
    },
    "onboard": {
        "module": onboard_cmd,
        "help": "Launch and manage first-run wizard",
        "description": "Launch the interactive first-run onboarding wizard for new users.",
        "subcommands": {},
        "examples": [
            "elara onboard",
        ],
        "arguments": [],
    },
    "start": {
        "module": None,
        "help": "Start the server",
        "description": "Start the ELARA server in the background with lifecycle management.",
        "subcommands": {},
        "examples": [
            "elara start",
        ],
        "arguments": [],
    },
    "stop": {
        "module": None,
        "help": "Stop the server",
        "description": "Stop the running ELARA server.",
        "subcommands": {},
        "examples": [
            "elara stop",
        ],
        "arguments": [],
    },
    "restart": {
        "module": None,
        "help": "Restart the server",
        "description": "Restart the ELARA server: stop, then start.",
        "subcommands": {},
        "examples": [
            "elara restart",
        ],
        "arguments": [],
    },
    "logs": {
        "module": None,
        "help": "Tail server logs",
        "description": "Tail the ELARA server logs. Can also tail specific agent logs.",
        "subcommands": {},
        "examples": [
            "elara logs",
            "elara logs --follow",
            "elara logs --agent researcher",
        ],
        "arguments": [
            "--follow, -f: Follow logs continuously",
            "--agent: Tail specific agent logs",
        ],
    },
    "audit": {
        "module": None,
        "help": "Audit log administration",
        "description": "Manage the tamper-resistant audit log. Provides trim, verify, and stats operations.",
        "subcommands": {
            "trim": {
                "help": "Trim orphaned audit log files beyond the max_files limit",
                "description": "Prune rotated audit log files so only max_files total files remain. Orphan files are deleted.",
                "arguments": [],
            },
        },
        "examples": [
            "elara audit trim",
        ],
        "arguments": [],
    },
    "version": {
        "module": None,
        "help": "Print version info",
        "description": "Print detailed version and build information for ELARA.",
        "subcommands": {},
        "examples": [
            "elara version",
        ],
        "arguments": [],
    },
}


def get_version_info() -> dict[str, str]:
    """Get comprehensive version and build information."""
    info = {
        "version": "0.1.0",
        "profile": "full",
        "install_path": "/opt/elara/current",
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "os": sys.platform,
        "uptime": "N/A",
    }

    # Try to get version from pyproject.toml
    try:
        pyproject_path = Path(__file__).parent.parent.parent.parent / "pyproject.toml"
        if pyproject_path.exists():
            content = pyproject_path.read_text()
            for line in content.splitlines():
                if line.strip().startswith("version ="):
                    info["version"] = line.split("=")[1].strip().strip('"')
                    break
    except Exception:
        pass

    # Try to get git commit hash
    try:
        repo_root = Path(__file__).parent.parent.parent.parent
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=2,
        )
        if result.returncode == 0:
            info["git_commit"] = result.stdout.strip()
    except Exception:
        pass

    # Try to get git tag
    try:
        repo_root = Path(__file__).parent.parent.parent.parent
        result = subprocess.run(
            ["git", "describe", "--tags", "--always"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=2,
        )
        if result.returncode == 0:
            info["git_describe"] = result.stdout.strip()
    except Exception:
        pass

    # Build date (from environment or current time)
    info["build_date"] = os.environ.get("ELARA_BUILD_DATE", datetime.now().isoformat()[:10])

    # Python implementation details
    info["python_implementation"] = sys.implementation.name
    info["python_executable"] = sys.executable

    # Package location
    try:
        spec = util.find_spec("elara")
        if spec and spec.origin:
            info["package_location"] = str(Path(spec.origin).parent.parent)
    except Exception:
        pass

    return info


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser with dynamic command discovery."""
    parser = argparse.ArgumentParser(
        prog="elara",
        description="ELARA - Personal AI Operating Layer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=True,
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"elara {get_version_info()['version']}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    # Dynamically create subparsers from registry
    for cmd_name, cmd_info in COMMAND_REGISTRY.items():
        cmd_parser = subparsers.add_parser(
            cmd_name,
            help=cmd_info["help"],
            description=cmd_info["description"],
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog=_generate_command_epilog(cmd_name, cmd_info),
        )

        # Add subcommands if any
        if cmd_info["subcommands"]:
            sub_subparsers = cmd_parser.add_subparsers(
                dest=f"{cmd_name}_command",
                required=True,
                metavar="<subcommand>",
            )
            for sub_name, sub_info in cmd_info["subcommands"].items():
                sub_parser = sub_subparsers.add_parser(
                    sub_name,
                    help=sub_info["help"],
                    description=sub_info["description"],
                    formatter_class=argparse.RawDescriptionHelpFormatter,
                    epilog=_generate_subcommand_epilog(sub_name, sub_info),
                )
                # Add subcommand-specific arguments
                for arg in sub_info.get("arguments", []):
                    if ":" in arg:
                        arg_name, arg_help = arg.split(":", 1)
                        arg_name = arg_name.strip()
                        arg_help = arg_help.strip()
                        if arg_name.startswith("--"):
                            sub_parser.add_argument(arg_name, help=arg_help)
                        else:
                            sub_parser.add_argument(arg_name, help=arg_help)

        # Add command-specific arguments
        for arg in cmd_info.get("arguments", []):
            if ":" in arg:
                arg_name, arg_help = arg.split(":", 1)
                arg_name = arg_name.strip()
                arg_help = arg_help.strip()
                if arg_name.startswith("--"):
                    cmd_parser.add_argument(arg_name, help=arg_help)
                else:
                    cmd_parser.add_argument(arg_name, help=arg_help)

        # Let the command module add its own arguments if it has add_arguments
        if cmd_info["module"] and hasattr(cmd_info["module"], "add_arguments"):
            cmd_info["module"].add_arguments(cmd_parser)

    # Add help command (command argument is optional)
    help_parser = subparsers.add_parser(
        "help",
        help="Show help for a command",
        description="Display help information for a specific command or show the main help if no command is specified.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    help_parser.add_argument(
        "target_command",
        nargs="*",
        help="Optional command to show help for (supports nested subcommands)",
    )

    return parser


def _generate_command_epilog(cmd_name: str, cmd_info: dict[str, Any]) -> str:
    """Generate epilog text for a command showing subcommands and examples."""
    lines = []

    if cmd_info["subcommands"]:
        lines.append("Subcommands:")
        for sub_name, sub_info in cmd_info["subcommands"].items():
            lines.append(f"  {sub_name:<12} {sub_info['help']}")

    if cmd_info["examples"]:
        lines.append("")
        lines.append("Examples:")
        for example in cmd_info["examples"]:
            lines.append(f"  {example}")

    return "\n".join(lines)


def _generate_subcommand_epilog(sub_name: str, sub_info: dict[str, Any]) -> str:
    """Generate epilog text for a subcommand."""
    lines = []

    if sub_info.get("arguments"):
        lines.append("Arguments:")
        for arg in sub_info["arguments"]:
            lines.append(f"  {arg}")

    return "\n".join(lines)


def main(args: list[str] | None = None) -> int:
    """Main entry point."""
    parser = create_parser()
    parsed = parser.parse_args(args)

    try:
        # Route to command handler
        if parsed.command == "guardian":
            return guardian_cmd.run(parsed)
        elif parsed.command == "status":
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
        elif parsed.command == "audit":
            return _run_audit(parsed)
        elif parsed.command == "admin":
            return admin_cmd.run(parsed)
        elif parsed.command == "onboard":
            return onboard_cmd.run(parsed)
        elif parsed.command == "version":
            return _run_version(parsed)
        elif parsed.command == "help":
            return _run_cli_help(parsed)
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


def _run_audit(args: argparse.Namespace) -> int:
    """Administer the tamper-resistant audit log."""
    from elara.log.audit_writer import AuditLogWriter

    if args.audit_command == "trim":
        import os as _os

        # DevNullKeyProvider requires the audit dev mode flag.
        _os.environ["ELARA_AUDIT_DEV_MODE"] = "1"
        from elara.log.audit_writer import AuditLogWriter

        writer = AuditLogWriter(
            directory="data/audit", max_files=10, dev_mode=True
        )
        writer._ensure_initialized()
        writer._prune_orphans()
        writer.close()  # refresh metadata
        print_info(f"Audit log trimmed: {writer._meta.get('files', [])}")
        print_info("Orphan files removed; only max_files entries retained.")
        return 0
    print_info("No audit subcommand given. Use 'elara audit trim'.")
    return 0


def _run_version(args: argparse.Namespace) -> int:
    """Print version info."""
    info = get_version_info()
    print_key_value_pairs(info, "ELARA Version Info")
    return 0


def _get_subparser_for_command(parser: argparse.ArgumentParser, command_parts: list[str]) -> tuple[argparse.ArgumentParser | None, list[str]]:
    """Walk through command parts to find the appropriate subparser.

    Returns (parser, remaining_parts) where remaining_parts are the parts
    that couldn't be resolved as a subcommand.
    """
    current_parser = parser
    for i, part in enumerate(command_parts):
        found = False
        for action in current_parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                if part in action.choices:
                    current_parser = action.choices[part]
                    found = True
                    break
        if not found:
            return None, command_parts[i:]
    return current_parser, []


def _run_cli_help(args: argparse.Namespace) -> int:
    """Run the help command."""
    parser = create_parser()

    if not hasattr(args, "target_command") or not args.target_command:
        parser.print_help()
        return 0

    # Handle nested subcommands like "help tools list"
    command_parts = args.target_command if isinstance(args.target_command, list) else [args.target_command]
    current_parser, remaining_parts = _get_subparser_for_command(parser, command_parts)

    if remaining_parts:
        print_error(f"Unknown command: {' '.join(remaining_parts)}")
        parser.print_help()
        return 1

    current_parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())