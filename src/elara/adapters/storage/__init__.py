"""Storage path adapter for ELARA.

Provides platform-specific directory paths for ELARA data, config, and runtime state.
Handles Linux, macOS, Windows, and Termux environments.
"""

import pathlib
from elara.adapters.platform import CURRENT_PLATFORM, IS_TERMUX, IS_LINUX, IS_MACOS, IS_WINDOWS, PLATFORM_DISPLAY
from elara.paths import get_adapter_base_dir, get_adapter_whatsapp_data_dir

# Base directory determination
def _get_base_dir() -> pathlib.Path:
    """Get the legacy adapter root through the shared path service."""
    return get_adapter_base_dir(
        is_termux=IS_TERMUX,
        is_windows=IS_WINDOWS,
        is_macos=IS_MACOS,
    )

# Config file path
CONFIG_PATH = pathlib.Path(__file__).parent.parent.parent.parent / ".env"

# Derived paths
BASE_DIR = _get_base_dir()

# Ensure base directory exists
BASE_DIR.mkdir(parents=True, exist_ok=True)

# Subdirectories
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
SESSIONS_DIR = BASE_DIR / "sessions"
MODELS_DIR = BASE_DIR / "models"
WHATSAPP_DIR = BASE_DIR / "whatsapp"
USERS_DIR = BASE_DIR / "users"
CACHE_DIR = BASE_DIR / "cache"
TEMP_DIR = BASE_DIR / "temp"

# WhatsApp-specific paths (Termux adaptive)
WHATSAPP_DATA_DIR = get_adapter_whatsapp_data_dir(
    is_termux=IS_TERMUX,
    is_windows=IS_WINDOWS,
    is_macos=IS_MACOS,
)
WHATSAPP_SESSION_DB = (
    WHATSAPP_DATA_DIR / "session.db" if IS_TERMUX else WHATSAPP_DIR / "session.db"
)
WHATSAPP_MEDIA_DIR = (
    WHATSAPP_DATA_DIR / "media" if IS_TERMUX else WHATSAPP_DIR / "media"
)

# Log file
LOG_FILE = LOGS_DIR / "elara.log"

# Runtime state
PID_FILE = BASE_DIR / "elara.pid"
ACTIVE_AGENTS_FILE = BASE_DIR / "active_agents.json"

# Initialize directories
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)
WHATSAPP_DIR.mkdir(parents=True, exist_ok=True)
USERS_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)
WHATSAPP_DATA_DIR.mkdir(parents=True, exist_ok=True) if IS_TERMUX else None


def get_path(path_key: str) -> pathlib.Path:
    """Get a configured path by key."""
    paths = {
        "base": BASE_DIR,
        "data": DATA_DIR,
        "logs": LOGS_DIR,
        "sessions": SESSIONS_DIR,
        "models": MODELS_DIR,
        "whatsapp": WHATSAPP_DIR,
        "whatsapp_session_db": WHATSAPP_SESSION_DB,
        "whatsapp_media": WHATSAPP_MEDIA_DIR,
        "config": CONFIG_PATH,
        "pid": PID_FILE,
        "agents": ACTIVE_AGENTS_FILE,
        "cache": CACHE_DIR,
        "temp": TEMP_DIR,
    }
    return paths.get(path_key, pathlib.Path(""))


def is_termux() -> bool:
    """Check if running in Termux environment."""
    return IS_TERMUX


def is_linux() -> bool:
    """Check if running on Linux."""
    return IS_LINUX


def is_macos() -> bool:
    """Check if running on macOS."""
    return IS_MACOS


def is_windows() -> bool:
    """Check if running on Windows."""
    return IS_WINDOWS


def get_base_dir() -> pathlib.Path:
    """Get the base ELARA data directory for the current platform."""
    return BASE_DIR


def get_display_name() -> str:
    """Get the human-readable platform name."""
    return PLATFORM_DISPLAY
