"""CLI commands package."""

from __future__ import annotations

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

__all__ = [
    "agents_cmd",
    "config_cmd",
    "doctor_cmd",
    "repair_cmd",
    "rollback_cmd",
    "status_cmd",
    "tools_cmd",
    "uninstall_cmd",
    "update_cmd",
]