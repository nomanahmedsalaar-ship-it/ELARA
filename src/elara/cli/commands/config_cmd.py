"""Config command implementation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from elara.cli.formatters import print_json, print_key_value_pairs, print_table, print_success, print_error, print_warning, print_info, confirm
from elara.paths import (
    get_config_dir,
    get_data_dir,
    get_runtime_dir,
    get_runtime_log_dir,
    get_whatsapp_media_dir,
    get_whatsapp_session_db,
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    pass


def run(args: argparse.Namespace) -> int:
    """Run the config command."""
    if args.config_command == "get":
        return _run_get(args)
    elif args.config_command == "set":
        return _run_set(args)
    elif args.config_command == "show":
        return _run_show(args)
    elif args.config_command == "reset":
        return _run_reset(args)
    elif args.config_command == "providers":
        return _run_providers(args)
    elif args.config_command == "path":
        return _run_path(args)
    return 1


def _get_config_path() -> Path:
    """Get the config file path."""
    config_dir = get_config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir / "settings.json"


def _load_config() -> dict[str, Any]:
    """Load configuration from file."""
    path = _get_config_path()
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return _default_config()


def _save_config(config: dict[str, Any]) -> None:
    """Save configuration to file."""
    path = _get_config_path()
    with open(path, "w") as f:
        json.dump(config, f, indent=2)


def _default_config() -> dict[str, Any]:
    """Get default configuration."""
    return {
        "version": "0.1.0",
        "install_date": "2026-11-07T00:00:00Z",
        "profile": "full",
        "update_channel": "stable",
        "server": {
            "host": "127.0.0.1",
            "port": 8001,
            "auto_start": True,
        },
        "database": {
            "path": "data/elara.db",
            "wal_mode": True,
        },
        "service": {
            "type": "systemd",
            "name": "elara-server",
        },
    }


def _get_nested(config: dict[str, Any], key: str) -> Any:
    """Get nested config value using dot notation."""
    parts = key.split(".")
    current = config
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def _set_nested(config: dict[str, Any], key: str, value: Any) -> None:
    """Set nested config value using dot notation."""
    parts = key.split(".")
    current = config
    for part in parts[:-1]:
        if part not in current:
            current[part] = {}
        current = current[part]
    # Try to parse value as JSON, fall back to string
    try:
        parsed = json.loads(value)
        current[parts[-1]] = parsed
    except json.JSONDecodeError:
        # Handle boolean strings
        if value.lower() == "true":
            current[parts[-1]] = True
        elif value.lower() == "false":
            current[parts[-1]] = False
        else:
            current[parts[-1]] = value


def _run_get(args: argparse.Namespace) -> int:
    """Get a config value."""
    config = _load_config()
    value = _get_nested(config, args.key)
    if value is None:
        print_error(f"Config key '{args.key}' not found")
        return 1
    print_info(f"{args.key} = {json.dumps(value)}")
    return 0


def _run_set(args: argparse.Namespace) -> int:
    """Set a config value."""
    config = _load_config()
    old_value = _get_nested(config, args.key)
    _set_nested(config, args.key, args.value)
    _save_config(config)
    print_success(f"Set {args.key} = {args.value}")

    # Emit audit event
    try:
        from elara.log import get_audit_writer
        writer = get_audit_writer()
        writer.record(
            event_type="config_modified",
            actor={"type": "user", "id": "cli", "session": "", "role": "admin"},
            action="config",
            target=args.key,
            outcome={"status": "modified"},
            details={"old_value": old_value, "new_value": args.value},
        )
    except Exception:
        pass

    return 0


def _run_show(args: argparse.Namespace) -> int:
    """Show all config (redacted secrets)."""
    config = _load_config()
    # Redact sensitive keys
    redacted = _redact_secrets(config)
    if args.json:
        print_json(redacted)
    else:
        print_key_value_pairs(redacted, "ELARA Configuration")
    return 0


def _redact_secrets(config: dict[str, Any], path: str = "") -> dict[str, Any]:
    """Recursively redact sensitive values."""
    sensitive_keys = {"api_key", "secret", "password", "token", "key"}
    result = {}
    for key, value in config.items():
        full_path = f"{path}.{key}" if path else key
        if any(sensitive in key.lower() for sensitive in sensitive_keys):
            result[key] = "[REDACTED]"
        elif isinstance(value, dict):
            result[key] = _redact_secrets(value, full_path)
        else:
            result[key] = value
    return result


def _run_reset(args: argparse.Namespace) -> int:
    """Reset to defaults."""
    if not args.confirm:
        if not confirm("This will reset all configuration to defaults. Continue?"):
            print_info("Cancelled")
            return 0
    _save_config(_default_config())
    print_success("Configuration reset to defaults")

    # Emit audit event
    try:
        from elara.log import get_audit_writer
        writer = get_audit_writer()
        writer.record(
            event_type="config_reset",
            actor={"type": "user", "id": "cli", "session": "", "role": "admin"},
            action="config",
            target="default",
            outcome={"status": "reset"},
        )
    except Exception:
        pass

    return 0


def _run_providers(args: argparse.Namespace) -> int:
    """Interactive provider setup wizard."""
    print_info("Provider setup wizard (placeholder)")
    print_info("This would prompt for:")
    print_info("  - Google Gemini API key")
    print_info("  - Ollama URL")
    print_info("  - YouTube API credentials")
    print_success("Provider configuration saved (placeholder)")
    return 0


def _build_path_inventory() -> list[dict[str, Any]]:
    """Describe known ELARA storage paths without reading file contents."""
    config_dir = get_config_dir()
    data_dir = get_data_dir()
    runtime_dir = get_runtime_dir()
    candidates = [
        ("Configuration directory", config_dir, "directory"),
        ("Configuration file", config_dir / "settings.json", "file"),
        ("Persistent data directory", data_dir, "directory"),
        ("Auth database", data_dir / "auth_users.db", "file"),
        ("Sessions database", data_dir / "sessions.db", "file"),
        ("Tasks database", data_dir / "tasks.db", "file"),
        ("Runtime directory", runtime_dir, "directory"),
        ("Server PID file", runtime_dir / "server.pid", "file"),
        ("Runtime logs directory", get_runtime_log_dir(), "directory"),
        ("WhatsApp session database", get_whatsapp_session_db(), "file"),
        ("WhatsApp media directory", get_whatsapp_media_dir(), "directory"),
        ("Credential vault", Path.home() / ".elara" / "vault" / "credentials.vault", "file"),
        ("Fallback encrypted master key", config_dir / ".elara_master_key.enc", "file"),
        ("Fallback master-key salt", config_dir / ".elara_master_key.salt", "file"),
        ("Fallback machine identifier", config_dir / ".machine_id", "file"),
        ("Legacy encrypted credentials", Path.home() / ".elara" / "vault" / "credentials.enc", "file"),
        ("Legacy credential key", Path.home() / ".elara" / "vault" / "credentials.enc.key", "file"),
        ("Legacy vault backups", Path.home() / ".elara" / "vault" / "backups", "directory"),
        ("Security audit log (working-directory default)", Path.cwd() / "data" / "security_audit.log", "file"),
    ]
    inventory = []
    for name, path, kind in candidates:
        try:
            exists = path.exists()
            is_dir = path.is_dir() if exists else False
            size_bytes = path.stat().st_size if exists and path.is_file() else None
        except OSError:
            exists = False
            is_dir = False
            size_bytes = None
        inventory.append({
            "name": name,
            "path": str(path),
            "kind": kind,
            "exists": exists,
            "is_directory": is_dir,
            "size_bytes": size_bytes,
        })
    return inventory


def _run_path(args: argparse.Namespace) -> int:
    """Show a read-only inventory of known ELARA storage paths."""
    config_dir = get_config_dir()
    data_dir = get_data_dir()
    inventory = _build_path_inventory()
    if getattr(args, "json", False):
        print_json({"read_only": True, "paths": inventory})
        return 0

    print_key_value_pairs({
        "Config directory": str(config_dir),
        "Data directory": str(data_dir),
        "Config file": str(config_dir / "settings.json"),
        "Database": str(data_dir / "auth_users.db"),
        "Logs": str(get_runtime_log_dir()),
    }, "ELARA Directories")
    print_table(
        ["Storage item", "Status", "Type", "Path"],
        [[item["name"], "present" if item["exists"] else "missing", item["kind"], item["path"]] for item in inventory],
        "ELARA Read-only Path Inventory",
    )
    return 0