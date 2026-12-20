"""Platform-aware persistent paths for ELARA application data."""

from __future__ import annotations

import os
import sys
from pathlib import Path, PosixPath, WindowsPath

# Capture the native path class before tests or callers override os.name.
_NATIVE_PATH = WindowsPath if sys.platform == "win32" else PosixPath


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
            return _NATIVE_PATH(root) / "ELARA"
        return Path.home() / "AppData" / "Local" / "ELARA"

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ELARA"

    xdg_root = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg_root:
        return Path(xdg_root).expanduser() / "elara"
    return Path.home() / ".local" / "share" / "elara"

def get_whatsapp_session_db() -> Path:
    """Return the current WhatsApp session DB path without relocating it."""
    configured = os.environ.get("ELARA_WHATSAPP_SESSION_DB", "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".elara" / "whatsapp" / "session.db"


def get_whatsapp_media_dir() -> Path:
    """Return the current WhatsApp media path without relocating it."""
    configured = os.environ.get("ELARA_WHATSAPP_MEDIA_DIR", "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".elara" / "whatsapp" / "media"


def get_runtime_dir() -> Path:
    """Return the legacy runtime root; changing it requires PID migration."""
    configured = os.environ.get("ELARA_RUNTIME_DIR", "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".elara"


def get_runtime_log_dir() -> Path:
    """Return the current runtime log directory."""
    return get_runtime_dir() / "logs"

def get_adapter_base_dir(
    *,
    is_termux: bool = False,
    is_windows: bool = False,
    is_macos: bool = False,
) -> Path:
    """Return the legacy adapter root without changing its on-disk location.

    Platform flags are supplied by the adapter's existing detector so this
    helper remains consistent with its Termux and platform compatibility.
    """
    if is_termux:
        return Path("/data/data/com.termux/files/home/.elara")
    if is_windows:
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / ".elara"
        return Path.home() / "AppData" / "Roaming" / ".elara"
    if is_macos:
        return Path.home() / "Library" / "Application Support" / ".elara"
    return Path.home() / ".elara"


def get_adapter_whatsapp_data_dir(
    *,
    is_termux: bool = False,
    is_windows: bool = False,
    is_macos: bool = False,
) -> Path:
    """Return the legacy adapter WhatsApp root, including Termux's special path."""
    if is_termux:
        return Path("/data/data/com.termux/files/whatsapp")
    return get_adapter_base_dir(
        is_windows=is_windows,
        is_macos=is_macos,
    ) / "whatsapp"
