"""Platform-aware persistent paths for ELARA application data."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def get_config_dir() -> Path:
    """Return the existing per-user configuration directory.

    This deliberately preserves ELARA's current on-disk location. Moving
    legacy configuration is a separate, manifest-backed migration task.
    """
    configured = os.environ.get("XDG_CONFIG_HOME", "").strip()
    root = Path(configured).expanduser() if configured else Path.home() / ".config"
    return root / "elara"


def get_data_dir() -> Path:
    """Return ELARA's stable per-user data directory.

    ELARA_DATA_DIR always takes precedence. Otherwise use the platform's
    standard per-user application-data location.
    """
    configured = os.environ.get("ELARA_DATA_DIR", "").strip()
    if configured:
        return Path(configured).expanduser()

    if os.name == "nt":
        root = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if root:
            return Path(root) / "ELARA"
        return Path.home() / "AppData" / "Local" / "ELARA"

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ELARA"

    xdg_root = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg_root:
        return Path(xdg_root).expanduser() / "elara"
    return Path.home() / ".local" / "share" / "elara"
