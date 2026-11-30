"""Platform detection and adapter selection for ELARA.

This module detects the current platform and provides the appropriate
adapter implementations for installation, runtime, storage, and networking.
"""

import platform
import sys
import os
from typing import Literal

# Platform detection
_PLATFORM = platform.system().lower()
_MACHINE = platform.machine().lower()

# Normalized platform names
if _PLATFORM in ("linux", "linux-gnu"):
    _NORMALIZED_PLATFORM: Literal["linux", "termux"] = "termux" if _MACHINE in ("aarch64", "arm64", "arm") else "linux"
elif _PLATFORM == "darwin":
    _NORMALIZED_PLATFORM = "macos"
elif _PLATFORM == "windows":
    _NORMALIZED_PLATFORM = "windows"
else:
    _NORMALIZED_PLATFORM = "unknown"

# Termux detection - check if running in Termux environment
_TERMUX = False
try:
    _TERMUX = "HOME" in os.environ and "/data/data" in os.environ.get("HOME", "")
    if not _TERMUX:
        _TERMUX = os.path.exists("/data/data/com.termux")
        _TERMUX = _TERMUX or "com.termux" in str(platform.libraries())
except Exception:
    pass

CURRENT_PLATFORM = _NORMALIZED_PLATFORM if not _TERMUX else "termux"
IS_TERMUX = CURRENT_PLATFORM == "termux"
IS_LINUX = CURRENT_PLATFORM == "linux"
IS_MACOS = CURRENT_PLATFORM == "macos"
IS_WINDOWS = CURRENT_PLATFORM == "windows"

# Machine architecture
MACHINE_ARCH = _MACHINE

# Platform display name
PLATFORM_DISPLAY = {
    "termux": "Android Termux",
    "linux": "Linux",
    "macos": "macOS", 
    "windows": "Windows",
}.get(CURRENT_PLATFORM, CURRENT_PLATFORM.capitalize())

print(f"ELARA Platform Detection: {CURRENT_PLATFORM} ({PLATFORM_DISPLAY})")
print(f"  IS_TERMUX: {IS_TERMUX}")
print(f"  IS_LINUX: {IS_LINUX}")
print(f"  IS_MACOS: {IS_MACOS}")
print(f"  IS_WINDOWS: {IS_WINDOWS}")
print(f"  MACHINE: {MACHINE_ARCH}")
