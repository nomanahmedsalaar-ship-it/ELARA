"""
MCP Channel for ELARA - MCP client manager, server catalog, and tool proxy.

This channel provides support for Model Context Protocol (MCP) servers,
including stdio and SSE transports, server installation and authorization,
connection state tracking, and dynamic tool proxying.
"""

from elara.channels.mcp.client import (
    MCPClientManager,
    MCPConnection,
    MCPServerInstaller,
    MCPServerToolProxy,
    MCP_CATALOG,
    MCPServer,
    ConnectionState,
)

# Compatibility aliases for callers that expect the old names
MCPToolProxy = MCPServerToolProxy


def create_proxy_tool(manager, conn_id, tool_name, tool_def):
    """Create a new proxy tool for the given MCP server tool."""
    return MCPServerToolProxy(manager, conn_id, tool_name, tool_def)


__all__ = [
    "MCPClientManager",
    "MCPConnection",
    "MCP_SERVER",
    "MCP_CATALOG",
    "MCPServerInstaller",
    "ConnectionState",
    "MCPToolProxy",
    "create_proxy_tool",
]
