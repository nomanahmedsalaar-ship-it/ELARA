"""
MCP Server catalog for ELARA.

Lists known Model Context Protocol servers that can be installed and configured
by the MCP client manager.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class MCPServer:
    """
    A known MCP server that can be installed and used with ELARA.
    """

    name: str
    display_name: str
    description: str
    install_command: str
    install_args: list[str] = field(default_factory=list)
    uri_example: str = ""
    transport: str = "stdio"  # 'stdio' or 'sse'
    default_args: dict[str, Any] = field(default_factory=dict)


# Official MCP servers (free & open source)
MCP_CATALOG: list[MCPServer] = [
    MCPServer(
        name="filesystem",
        display_name="Filesystem",
        description="Read, list, and search files on the local filesystem.",
        install_command="npx",
        install_args=["-y", "@modelcontextprotocol/server-filesystem"],
        uri_example="/some/directory",
        transport="stdio",
        default_args={"directory": "/tmp"},
    ),
    MCPServer(
        name="git",
        display_name="Git",
        description="Clone and operate on git repositories.",
        install_command="npx",
        install_args=["-y", "@modelcontextprotocol/server-git"],
        uri_example="https://github.com/user/repo.git",
        transport="stdio",
        default_args={"repository": "/tmp/repo"},
    ),
]

# Alias for backward compatibility
MCP_SERVER = MCPServer
