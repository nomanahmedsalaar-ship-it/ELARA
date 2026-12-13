"""Uninstall command implementation."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from elara.cli.formatters import (
    print_error, print_info, print_success, print_warning, confirm,
)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add command-specific arguments."""
    parser.add_argument("--force", action="store_true", help="Remove without confirmation")
    parser.add_argument("--keep-data", action="store_true", help="Preserve user data")
    parser.add_argument("--keep-config", action="store_true", help="Preserve user configuration")


def _installation_root() -> Path:
    """Resolve the source/install root containing this ELARA package."""
    root = Path(__file__).resolve().parents[4]
    if not (root / "pyproject.toml").is_file():
        raise RuntimeError(f"Could not safely identify ELARA installation root: {root}")
    return root


def run(args: argparse.Namespace) -> int:
    """Remove ELARA from the current platform, failing rather than faking success."""
    if os.name != "nt":
        print_error("This uninstall command currently supports Windows only. No files were removed.")
        return 1

    try:
        root = _installation_root()
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
        bin_dir = local / "Programs" / "ELARA" / "bin"
        data_dir = local / "ELARA"
        config_dir = roaming / "ELARA"

        print_warning("This will remove the ELARA installation from this computer.")
        print_info(f"Installation: {root}")
        print_info(f"Launcher: {bin_dir}")
        if not args.keep_data:
            print_info(f"User data: {data_dir}")
        if not args.keep_config:
            print_info(f"User config: {config_dir}")

        if not args.force and not confirm("Continue with uninstall?"):
            print_info("Uninstall cancelled")
            return 0

        # Stop only processes whose command line explicitly points into this install.
        try:
            import subprocess
            result = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "$root = [regex]::Escape($args[0]); "
                 "Get-CimInstance Win32_Process | "
                 "Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match $root } | "
                 "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop }",
                 str(root)],
                capture_output=True, text=True, timeout=20,
            )
            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip() or "Could not stop ELARA processes")
        except FileNotFoundError:
            print_warning("PowerShell was not found; no process-stop action was performed.")

        targets = [bin_dir]
        if not args.keep_config and config_dir != data_dir:
            targets.append(config_dir)
        if not args.keep_data and data_dir != root:
            targets.append(data_dir)

        for target in targets:
            if target.exists():
                shutil.rmtree(target)

        # The package may be executing from inside this directory; Windows
        # permits deleting the installed source after the launcher is removed.
        if root.exists():
            shutil.rmtree(root)

        remaining = [str(p) for p in [root, bin_dir]
                     if p.exists()]
        if not args.keep_data and data_dir != root and data_dir.exists():
            remaining.append(str(data_dir))
        if not args.keep_config and config_dir != data_dir and config_dir.exists():
            remaining.append(str(config_dir))
        if remaining:
            raise RuntimeError("Some ELARA paths remain: " + ", ".join(remaining))

        print_success("ELARA application, launcher, and selected local data/configuration were removed.")
        print_warning("Credentials in Windows Credential Manager were not modified.")
        return 0
    except Exception as exc:
        print_error(f"ELARA uninstall failed: {exc}")
        return 1
