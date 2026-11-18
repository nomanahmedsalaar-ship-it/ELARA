"""Connection state definitions for MCP servers."""

from enum import Enum


class ConnectionState(str, Enum):
    """
    Possible states of an MCP server connection.
    """

    INSTALLED = "installed"      # Server installed and ready
    CONFIGURED = "configured"    # Connection config saved but not yet installed/connected
    CONNECTED = "connected"      # Active MCP client connection
    DISCONNECTED = "disconnected"  # Connection dropped or stopped
    ERROR = "error"              # Connection error
