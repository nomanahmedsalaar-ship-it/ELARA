"""
MCP client manager for ELARA.

Provides an MCP client that can connect to MCP servers via stdio or SSE
transports, manage connection states, install servers from a catalog,
authorize credentials securely in the SecurityEngine vault, and expose
MCP server tools as ELARA tools dynamically.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from mcp import Client as MCPClient
from mcp.client.stdio import StdioServerParameters

from elara.channels.mcp.catalog import MCP_CATALOG, MCPServer
from elara.channels.mcp.state import ConnectionState
from elara.security import get_security_engine
from elara.tools.base import ToolResult


@dataclass
class MCPConnection:
    """A connection to an MCP server with metadata and state tracking."""

    id: str
    name: str
    server: str  # key in MCP_CATALOG
    transport: str  # 'stdio' or 'sse'
    config: dict = field(default_factory=dict)
    state: ConnectionState = ConnectionState.CONFIGURED
    enabled: bool = True
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    last_used: Optional[str] = None
    last_error: Optional[str] = None
    tool_proxy_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "server": self.server,
            "transport": self.transport,
            "config": self.config,
            "state": self.state.value,
            "enabled": self.enabled,
            "created_at": self.created_at,
            "last_used": self.last_used,
            "last_error": self.last_error,
            "tool_proxy_ids": self.tool_proxy_ids,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MCPConnection":
        if "state" in data and isinstance(data["state"], str):
            data["state"] = ConnectionState(data["state"])
        return cls(**data)


class MCPClientManager:
    """
    Manage MCP server connections: install, authorize, connect, disconnect,
    list tools, call tools, and expose tools dynamically as ELARA tools.
    """

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.storage_path = self.workspace / ".elara_mcp_connections.json"
        self._connections: dict[str, MCPConnection] = {}
        self._lock = threading.RLock()
        self._clients: dict[str, MCPClient] = {}
        self._load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for conn_data in data:
                    conn = MCPConnection.from_dict(conn_data)
                    self._connections[conn.id] = conn
            except Exception:
                pass

    def _save(self) -> None:
        try:
            data = [conn.to_dict() for conn in self._connections.values()]
            self.storage_path.write_text(
                json.dumps(data, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------
    def add_connection(
        self,
        name: str,
        server: str,
        transport: str,
        config: dict | None = None,
        credentials: dict | None = None,
    ) -> MCPConnection:
        """Add a new MCP connection and store any credentials securely."""
        server_def = self._find_server(server)
        if not server_def:
            raise ValueError(f"Unknown MCP server: {server}")

        if transport not in ("stdio", "sse"):
            raise ValueError("Transport must be 'stdio' or 'sse'")

        # Store credentials securely in the vault
        self._store_credentials(server, credentials)

        conn = MCPConnection(
            id=self._generate_id(),
            name=name,
            server=server,
            transport=transport,
            config=config or {},
            state=ConnectionState.CONFIGURED,
        )

        with self._lock:
            self._connections[conn.id] = conn
            self._save()
        return conn

    def list_connections(self) -> list[dict]:
        with self._lock:
            return [conn.to_dict() for conn in self._connections.values()]

    def get_connection(self, conn_id: str) -> Optional[MCPConnection]:
        with self._lock:
            return self._connections.get(conn_id)

    def enable(self, conn_id: str) -> bool:
        with self._lock:
            conn = self._connections.get(conn_id)
            if not conn:
                return False
            conn.enabled = True
            self._save()
            return True

    def disable(self, conn_id: str) -> bool:
        with self._lock:
            conn = self._connections.get(conn_id)
            if not conn:
                return False
            conn.enabled = False
            self._save()
            return True

    def remove(self, conn_id: str) -> bool:
        with self._lock:
            conn = self._connections.pop(conn_id, None)
            if not conn:
                return False
            # Disconnect if active
            if conn.id in self._clients:
                try:
                    self._disconnect_client(conn.id)
                except Exception:
                    pass
            self._save()
            return True

    # ------------------------------------------------------------------
    # Installation
    # ------------------------------------------------------------------
    def install(self, conn_id: str) -> dict:
        """Install the MCP server binary from catalog."""
        conn = self.get_connection(conn_id)
        if not conn:
            return {"success": False, "error": f"Connection not found: {conn_id}"}

        if conn.state == ConnectionState.INSTALLED:
            return {"success": True, "message": "Server already installed"}

        server_def = self._find_server(conn.server)
        if not server_def:
            return {"success": False, "error": f"Unknown server: {conn.server}"}

        installer = MCPServerInstaller(server_def)
        result = installer.install(conn.config)
        if result.get("success"):
            conn.state = ConnectionState.INSTALLED
            with self._lock:
                self._save()
            return {"success": True, "message": "Server installed"}
        return result

    # ------------------------------------------------------------------
    # Authorization (secure credential storage)
    # ------------------------------------------------------------------
    def _store_credentials(self, server: str, credentials: dict | None) -> dict:
        """Store credentials in the SecurityEngine vault."""
        engine = get_security_engine()
        vault = engine.vault
        # Use a stable site/username for the connection credentials
        site = f"mcp-{server}"
        if not credentials:
            return {"success": True, "message": "No credentials provided"}
        import json
        password = json.dumps(credentials)
        vault.store_credential(site, "token", password)
        return {"success": True, "message": "Credentials stored"}

    def _retrieve_credentials(self, conn_id: str) -> Optional[dict]:
        conn = self.get_connection(conn_id)
        if not conn:
            return None
        engine = get_security_engine()
        vault = engine.vault
        site = f"mcp-{conn.server}"
        password = vault.retrieve_credential(site, "token")
        if password:
            try:
                return json.loads(password)
            except Exception:
                return None
        return None

    # ------------------------------------------------------------------
    # Connection control
    # ------------------------------------------------------------------
    def connect(self, conn_id: str) -> dict:
        conn = self.get_connection(conn_id)
        if not conn:
            return {"success": False, "error": f"Connection not found: {conn_id}"}

        if not conn.enabled:
            return {"success": False, "error": "Connection disabled"}

        # Ensure the server is installed
        if conn.state not in (ConnectionState.INSTALLED, ConnectionState.CONFIGURED):
            install_result = self.install(conn_id)
            if not install_result.get("success"):
                return install_result

        # Build the server command and arguments
        server_def = self._find_server(conn.server)
        if not server_def:
            return {"success": False, "error": f"Unknown server: {conn.server}"}

        transport_client = self._create_transport(conn)
        if not transport_client:
            return {"success": False, "error": "Failed to create transport"}

        try:
            asyncio.run(self._connect_async(conn, transport_client))
            return {"success": True, "message": f"Connected to {conn.name}"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _disconnect_client(self, conn_id: str) -> None:
        client = self._clients.pop(conn_id, None)
        if client is not None:
            # Clean up async resources
            try:
                asyncio.run(client.__aexit__(None, None, None))
            except Exception:
                pass

    def disconnect(self, conn_id: str) -> dict:
        conn = self.get_connection(conn_id)
        if not conn:
            return {"success": False, "error": f"Connection not found: {conn_id}"}

        self._disconnect_client(conn_id)
        conn.state = ConnectionState.CONFIGURED
        conn.last_error = None
        with self._lock:
            self._save()
        return {"success": True, "message": "Disconnected"}

    # ------------------------------------------------------------------
    # Tool proxy
    # ------------------------------------------------------------------
    def list_tools(self, conn_id: str) -> dict:
        conn = self.get_connection(conn_id)
        if not conn or conn.state != ConnectionState.CONNECTED:
            return {"success": False, "error": "Not connected"}

        client = self._clients.get(conn_id)
        if client is None:
            return {"success": False, "error": "No client for connection"}

        try:
            result = asyncio.run(client.list_tools())
            tools = [
                {
                    "name": t.name,
                    "description": t.description or "",
                    "input_schema": t.input_schema,
                }
                for t in result.tools
            ]
            return {"success": True, "tools": tools}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def call_tool(self, conn_id: str, tool_name: str, arguments: dict) -> dict:
        conn = self.get_connection(conn_id)
        if not conn or conn.state != ConnectionState.CONNECTED:
            return {"success": False, "error": "Not connected"}

        client = self._clients.get(conn_id)
        if client is None:
            return {"success": False, "error": "No client for connection"}

        try:
            result = asyncio.run(client.call_tool(tool_name, arguments))
            # Convert result to a plain dict
            if hasattr(result, "structured_content") and result.structured_content:
                return {"success": True, "result": result.structured_content}
            else:
                return {"success": True, "result": {"content": result.content}}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ------------------------------------------------------------------
    # Tool proxy registration
    # ------------------------------------------------------------------
    def export_tools(
        self,
        conn_id: str,
        tool_names: list[str],
        registry: Any | None = None,
    ) -> dict:
        """
        Expose MCP server tools as ELARA dynamic tools.

        If a ToolRegistry is provided, each proxy tool is registered in it.
        Returns the list of proxy tool names.
        """
        conn = self.get_connection(conn_id)
        if not conn or conn.state != ConnectionState.CONNECTED:
            return {"success": False, "error": "Not connected"}

        client = self._clients.get(conn_id)
        if client is None:
            return {"success": False, "error": "No client for connection"}

        try:
            result = asyncio.run(client.list_tools())
            tools = result.tools
            if tool_names:
                tools = [t for t in tools if t.name in tool_names]

            created = []
            for tool_def in tools:
                proxy = MCPServerToolProxy(
                    self, conn_id, tool_def.name, tool_def
                )
                if registry is not None:
                    registry.register(proxy)
                conn.tool_proxy_ids.append(proxy.name)
                with self._lock:
                    self._save()
                created.append(proxy.name)
            return {"success": True, "proxy_tools": created}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _find_server(self, server_name: str) -> Optional[MCPServer]:
        for s in MCP_CATALOG:
            if s.name == server_name:
                return s
        return None

    def _generate_id(self) -> str:
        import uuid
        return str(uuid.uuid4())[:8]

    def _create_transport(self, conn: MCPConnection) -> Any:
        """
        Return a ready-to-use transport object for the MCP client.
        For stdio, we return a StdioServerParameters; for SSE, a URL string.
        The MCPClient will handle the connection.
        """
        server_def = self._find_server(conn.server)
        if not server_def:
            return None

        if conn.transport == "stdio":
            command = server_def.install_command
            args = list(server_def.install_args)

            # Append config-specific arguments
            if conn.config.get("args"):
                args.extend(conn.config["args"])

            # For filesystem server, append directory
            if conn.server == "filesystem":
                args.append(conn.config.get("directory", "/tmp"))

            env = dict(os.environ)
            env.update(conn.config.get("env", {}))

            params = StdioServerParameters(
                command=command,
                args=args,
                env=env,
                cwd=conn.config.get("cwd"),
            )
            return params

        elif conn.transport == "sse":
            url = conn.config.get("url")
            if not url:
                return {"error": "SSE transport requires a URL in config"}
            return url
        else:
            return {"error": f"Unsupported transport: {conn.transport}"}

    async def _connect_async(self, conn: MCPConnection, transport: Any) -> None:
        """
        Establish an MCP client connection using the provided transport.
        """
        if isinstance(transport, dict) and "error" in transport:
            raise ValueError(transport["error"])

        if conn.transport == "stdio":
            # transport is a StdioServerParameters
            client = MCPClient(server=transport)
            await client.__aenter__()
            self._clients[conn.id] = client
            conn.state = ConnectionState.CONNECTED
            conn.last_used = datetime.now(timezone.utc).isoformat()
            with self._lock:
                self._save()
        elif conn.transport == "sse":
            # transport is a URL string
            client = MCPClient(server=transport)
            await client.__aenter__()
            self._clients[conn.id] = client
            conn.state = ConnectionState.CONNECTED
            conn.last_used = datetime.now(timezone.utc).isoformat()
            with self._lock:
                self._save()
        else:
            raise ValueError(f"Unsupported transport: {conn.transport}")

    async def _list_tools_async(self, conn_id: str) -> dict:
        conn = self.get_connection(conn_id)
        if not conn or conn.state != ConnectionState.CONNECTED:
            return {"success": False, "error": "Not connected"}
        client = self._clients.get(conn_id)
        if client is None:
            return {"success": False, "error": "No client for connection"}
        try:
            result = await client.list_tools()
            tools = [
                {
                    "name": t.name,
                    "description": t.description or "",
                    "input_schema": t.input_schema,
                }
                for t in result.tools
            ]
            return {"success": True, "tools": tools}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def _call_tool_async(self, conn_id: str, tool_name: str, arguments: dict) -> dict:
        conn = self.get_connection(conn_id)
        if not conn or conn.state != ConnectionState.CONNECTED:
            return {"success": False, "error": "Not connected"}
        client = self._clients.get(conn_id)
        if client is None:
            return {"success": False, "error": "No client for connection"}
        try:
            result = await client.call_tool(tool_name, arguments)
            if hasattr(result, "structured_content") and result.structured_content:
                return {"success": True, "result": result.structured_content}
            else:
                return {"success": True, "result": {"content": result.content}}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def _export_tools_async(self, conn_id: str, tool_names: list[str], registry: Any | None = None) -> dict:
        conn = self.get_connection(conn_id)
        if not conn or conn.state != ConnectionState.CONNECTED:
            return {"success": False, "error": "Not connected"}
        client = self._clients.get(conn_id)
        if client is None:
            return {"success": False, "error": "No client for connection"}
        try:
            result = await client.list_tools()
            tools = result.tools
            if tool_names:
                tools = [t for t in tools if t.name in tool_names]
            created = []
            for tool_def in tools:
                proxy = MCPServerToolProxy(self, conn_id, tool_def.name, tool_def)
                if registry is not None:
                    registry.register(proxy)
                conn.tool_proxy_ids.append(proxy.name)
                with self._lock:
                    self._save()
                created.append(proxy.name)
            return {"success": True, "proxy_tools": created}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    async def _disconnect_async(self, conn_id: str) -> dict:
        conn = self.get_connection(conn_id)
        if not conn:
            return {"success": False, "error": f"Connection not found: {conn_id}"}
        client = self._clients.pop(conn_id, None)
        if client is not None:
            await client.__aexit__(None, None, None)
        conn.state = ConnectionState.CONFIGURED
        conn.last_error = None
        with self._lock:
            self._save()
        return {"success": True, "message": "Disconnected"}


# ----------------------------------------------------------------------
# Installer
# ----------------------------------------------------------------------
class MCPServerInstaller:
    """
    Install an MCP server from a catalog entry.
    Uses the command and arguments specified in the catalog.
    """

    def __init__(self, server_def: MCPServer) -> None:
        self.server_def = server_def

    def install(self, config: dict | None = None) -> dict:
        """Install the server. Returns a result dict."""
        config = config or {}
        command = self.server_def.install_command

        # Verify the command is available in PATH (e.g., npx)
        if shutil.which(command) is None:
            return {
                "success": False,
                "error": f"Command '{command}' not found in PATH",
            }

        # For npx, the actual server package will be downloaded when connecting.
        # Here we simply mark the server as installed.
        return {"success": True, "message": "Server installed"}


# ----------------------------------------------------------------------
# Tool proxy
# ----------------------------------------------------------------------
class MCPServerToolProxy:
    """
    A dynamic ELARA tool that proxies calls to an MCP server tool.
    Implements the standard Tool interface.
    """

    def __init__(
        self,
        manager: MCPClientManager,
        conn_id: str,
        tool_name: str,
        tool_def: Any,
    ) -> None:
        self._manager = manager
        self._conn_id = conn_id
        self._tool_name = tool_name
        self._description = tool_def.description or tool_name
        self._name = f"mcp_{conn_id}_{tool_name}"

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    def execute(self, **arguments: Any) -> ToolResult:
        result = self._manager.call_tool(self._conn_id, self._tool_name, arguments)
        if result.get("success"):
            return ToolResult(
                success=True,
                output=json.dumps(result.get("result", {})),
            )
        else:
            return ToolResult(
                success=False,
                output="",
                error=result.get("error", "Tool call failed"),
            )
