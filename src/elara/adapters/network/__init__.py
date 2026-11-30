"""Network adapter for ELARA.

Provides platform-appropriate network configuration including host binding,
port selection, and network interface detection.
"""

import os
import socket
from elara.adapters.platform import CURRENT_PLATFORM, IS_TERMUX, IS_LINUX, IS_MACOS, IS_WINDOWS


def get_default_host() -> str:
    """Get the default host binding based on platform.
    
    Returns:
        str: Default host address (127.0.0.1 for security, 0.0.0.0 for LAN)
    """
    # Default to 127.0.0.1 for security; override via ELARA_HOST env var
    # Termux may default to 0.0.0.0 for phone access
    if IS_TERMUX:
        # Termux: prefer all-interfaces for phone access
        return "0.0.0.0"
    else:
        # Desktop: default to loopback, allow override
        return "127.0.0.1"


def get_default_port() -> int:
    """Get the default port based on platform.
    
    Returns:
        int: Default port number
    """
    # Standard port; can be overridden via ELARA_PORT env var
    return 8000


def get_env_host() -> str:
    """Get the ELARA_HOST environment variable value, or default."""
    return os.getenv("ELARA_HOST", get_default_host())


def get_env_port() -> int:
    """Get the ELARA_PORT environment variable value, or default."""
    try:
        return int(os.getenv("ELARA_PORT", str(get_default_port())))
    except (ValueError, TypeError):
        return get_default_port()


def is_local_only() -> bool:
    """Check if the server is configured to run locally only."""
    host = get_env_host()
    return host in ("127.0.0.1", "localhost", "::1")


def get_bind_address() -> str:
    """Get the full bind address string for uvicorn."""
    host = get_env_host()
    port = get_env_port()
    return f"{host}:{port}"


def detect_local_ip() -> str:
    """Detect the device's local IP address on the LAN.
    
    Returns:
        str: Local IP address, or 127.0.0.1 if detection fails
    """
    try:
        # Connect to a remote address to determine local IP
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        return local_ip
    except Exception:
        return "127.0.0.1"


# Platform-specific hostname mapping
_PLATFORM_HOST_MAP = {
    "termux": "0.0.0.0",  # Always all interfaces for phone access
    "linux": "127.0.0.1",  # Secure default
    "macos": "127.0.0.1",  # Secure default
    "windows": "127.0.0.1",  # Secure default
}

_PLATFORM_PORT_MAP = {
    "termux": 8000,
    "linux": 8000,
    "macos": 8000,
    "windows": 8000,
}


def get_platform_host() -> str:
    """Get the platform-appropriate default host."""
    return _PLATFORM_HOST_MAP.get(CURRENT_PLATFORM, "127.0.0.1")


def get_platform_port() -> int:
    """Get the platform-appropriate default port."""
    return _PLATFORM_PORT_MAP.get(CURRENT_PLATFORM, 8000)


def should_expose_on_lan() -> bool:
    """Check if the platform should expose ELARA on LAN by default."""
    # Termux: yes for phone access; desktops: no by default
    return CURRENT_PLATFORM == "termux"


def get_phone_access_url() -> str:
    """Get the URL phone users should use to access ELARA."""
    if IS_TERMUX or not is_local_only():
        local_ip = detect_local_ip()
        port = get_env_port()
        return f"http://{local_ip}:{port}"
    else:
        return "http://127.0.0.1:" + str(get_env_port())
