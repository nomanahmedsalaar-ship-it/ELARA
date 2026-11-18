"""
MCP connections management tool for ELARA.

Provides actions to add, list, update, remove, install, authorize, connect,
disconnect, list tools, call tools, and expose MCP server tools as dynamic
ELARA tools.  This tool follows the same pattern as
``elara/tools/manage_connections.py`` but is focused on the MCP connector.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.registry import ToolRegistry
from elara.tools.schema import ToolParameter, ToolSchema

from elara.channels.mcp.client import (
    MCPClientManager,
    MCPConnection,
)
from elara.channels.mcp.catalog import MCP_CATALOG


@dataclass
class MCPConnectionToolState:
    """Internal representation of a connection for the tool."""

    id: str
    name: str
    server: str
    transport: str
    config: dict
    state: str
    enabled: bool
    created_at: str
    last_used: str | None
    last_error: str | None


class MCPServerManagerTool(Tool):
    """
    Tool for managing MCP server connections inside ELARA.
    """

    name = "mcp_connections"
    description = (
        "Manage MCP server connections: add, list, get, update, remove, enable, disable, "
        "install, authorize, connect, disconnect, list tools, call tools, and export proxy tools. "
        "Supports stdio and SSE transports. Credentials are stored securely in ELARA's "
        "SecurityEngine vault. Connection states: installed, configured, connected."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.storage_path = self.workspace / ".elara_mcp_connections.json"
        self._manager = MCPClientManager(workspace=str(self.workspace))
        self._lock = threading.RLock()
        self._load()

    # ------------------------------------------------------------------
    # Schema / tools
    # ------------------------------------------------------------------
    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description=(
                        "Action: add, list, get, update, remove, enable, disable, "
                        "install, authorize, connect, disconnect, list_tools, "
                        "call_tool, export_tools"
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="id",
                    type="string",
                    description="Connection ID (for get, update, remove, enable, disable, install, authorize, connect, disconnect, list_tools, call_tool, export_tools)",
                    required=False,
                ),
                ToolParameter(
                    name="name",
                    type="string",
                    description="User-friendly name for the connection",
                    required=False,
                ),
                ToolParameter(
                    name="server",
                    type="string",
                    description="MCP server name (e.g., filesystem, git)",
                    required=False,
                ),
                ToolParameter(
                    name="transport",
                    type="string",
                    description="Transport: stdio or sse",
                    required=False,
                ),
                ToolParameter(
                    name="config",
                    type="object",
                    description="Server-specific configuration, e.g., {'directory': '/tmp'}",
                    required=False,
                ),
                ToolParameter(
                    name="credentials",
                    type="object",
                    description="Credentials to authorize (e.g., {'token': 'abc123'})",
                    required=False,
                ),
                ToolParameter(
                    name="tool_name",
                    type="string",
                    description="MCP tool name (for call_tool, export_tools)",
                    required=False,
                ),
                ToolParameter(
                    name="arguments",
                    type="object",
                    description="Arguments for the MCP tool (for call_tool)",
                    required=False,
                ),
                ToolParameter(
                    name="tool_names",
                    type="array",
                    items={"type": "string"},
                    description="List of tool names to export (for export_tools)",
                    required=False,
                ),
            ),
        )

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def execute(
        self,
        action: str = "",
        id: str = "",
        name: str = "",
        server: str = "",
        transport: str = "",
        config: dict | None = None,
        credentials: dict | None = None,
        tool_name: str = "",
        arguments: dict | None = None,
        tool_names: list[str] | None = None,
        **extra_args: Any,
    ) -> ToolResult:
        action = (action or "").lower().strip()
        config = config or {}

        if action == "add":
            return self._add(name, server, transport, config)
        if action == "list":
            return self._list()
        if action == "get":
            return self._get(id)
        if action == "update":
            return self._update(id, name, server, transport, config)
        if action == "remove":
            return self._remove(id)
        if action == "enable":
            return self._enable(id)
        if action == "disable":
            return self._disable(id)
        if action == "install":
            return self._install(id)
        if action == "authorize":
            return self._authorize(id, credentials or {})
        if action == "connect":
            return self._connect(id)
        if action == "disconnect":
            return self._disconnect(id)
        if action == "list_tools":
            return self._list_tools(id)
        if action == "call_tool":
            return self._call_tool(id, tool_name, arguments or {})
        if action == "export_tools":
            return self._export_tools(id, tool_names or [])
        return ToolResult(
            success=False,
            output="",
            error=f"Unknown action: {action}. Valid: add, list, get, update, remove, enable, disable, install, authorize, connect, disconnect, list_tools, call_tool, export_tools",
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for conn_data in data:
                    conn = MCPConnection.from_dict(conn_data)
                    self._manager._connections[conn.id] = conn
            except Exception:
                pass

    def _save(self) -> None:
        try:
            data = [conn.to_dict() for conn in self._manager._connections.values()]
            self.storage_path.write_text(
                json.dumps(data, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def _to_state(self, conn: MCPConnection | dict) -> dict:
        """Return connection state as a dict (for tool serialization)."""
        if isinstance(conn, dict):
            return conn
        return {
            "id": conn.id,
            "name": conn.name,
            "server": conn.server,
            "transport": conn.transport,
            "config": conn.config,
            "state": conn.state.value,
            "enabled": conn.enabled,
            "created_at": conn.created_at,
            "last_used": conn.last_used,
            "last_error": conn.last_error,
        }

    def _safe_conn(self, conn: MCPConnection) -> dict:
        """Return connection info without sensitive credentials."""
        safe = self._to_state(conn)
        # Do not expose credentials
        safe.pop("credentials", None)
        return safe

    # ------------------------------------------------------------------
    # Actions implementation
    # ------------------------------------------------------------------
    def _add(self, name: str, server: str, transport: str, config: dict) -> ToolResult:
        if not name.strip():
            return ToolResult(success=False, output="", error="Name cannot be empty")
        if not server.strip():
            return ToolResult(success=False, output="", error="Server cannot be empty")
        if transport not in ("stdio", "sse"):
            return ToolResult(
                success=False, output="", error="Transport must be 'stdio' or 'sse'"
            )

        # Validate server exists in catalog
        server_def = self._get_catalog_server(server)
        if not server_def:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown MCP server: {server}. Available: {', '.join([s.name for s in MCP_CATALOG])}",
            )

        try:
            conn = self._manager.add_connection(
                name=name.strip(),
                server=server.lower(),
                transport=transport,
                config=config,
            )
            self._save()
            return ToolResult(
                success=True,
                output=json.dumps({"action": "added", "connection": self._safe_conn(conn)}, indent=2),
            )
        except ValueError as exc:
            return ToolResult(success=False, output="", error=str(exc))

    def _list(self) -> ToolResult:
        conns = self._manager.list_connections()
        return ToolResult(
            success=True, output=json.dumps([self._safe_conn(c) for c in conns], indent=2)
        )

    def _get(self, conn_id: str) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for get")
        conn = self._manager.get_connection(conn_id)
        if not conn:
            return ToolResult(success=False, output="", error=f"Connection not found: {conn_id}")
        return ToolResult(success=True, output=json.dumps({"connection": self._safe_conn(conn)}, indent=2))

    def _update(self, conn_id: str, name: str, server: str, transport: str, config: dict) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for update")
        with self._lock:
            conn = self._manager.get_connection(conn_id)
            if not conn:
                return ToolResult(success=False, output="", error=f"Connection not found: {conn_id}")
            if name.strip():
                conn.name = name.strip()
            if server.strip():
                # Validate server exists
                server_def = self._get_catalog_server(server)
                if not server_def:
                    return ToolResult(
                        success=False,
                        output="",
                        error=f"Unknown MCP server: {server}",
                    )
                conn.server = server.lower()
            if transport:
                if transport not in ("stdio", "sse"):
                    return ToolResult(
                        success=False, output="", error="Transport must be 'stdio' or 'sse'"
                    )
                conn.transport = transport
            if config:
                conn.config.update(config)
            self._save()
        return ToolResult(
            success=True,
            output=json.dumps({"action": "updated", "connection": self._safe_conn(conn)}, indent=2),
        )

    def _remove(self, conn_id: str) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for remove")
        with self._lock:
            conn = self._manager.get_connection(conn_id)
            if not conn:
                return ToolResult(success=False, output="", error=f"Connection not found: {conn_id}")
            self._manager.remove(conn_id)
            self._save()
        return ToolResult(
            success=True,
            output=json.dumps({"action": "removed", "id": conn_id, "name": conn.name}, indent=2),
        )

    def _enable(self, conn_id: str) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for enable")
        success = self._manager.enable(conn_id)
        if not success:
            return ToolResult(success=False, output="", error=f"Connection not found: {conn_id}")
        return ToolResult(success=True, output=json.dumps({"action": "enabled", "id": conn_id}, indent=2))

    def _disable(self, conn_id: str) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for disable")
        success = self._manager.disable(conn_id)
        if not success:
            return ToolResult(success=False, output="", error=f"Connection not found: {conn_id}")
        return ToolResult(success=True, output=json.dumps({"action": "disabled", "id": conn_id}, indent=2))

    def _install(self, conn_id: str) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for install")
        result = self._manager.install(conn_id)
        if result.get("success"):
            self._save()
            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "action": "installed",
                        "id": conn_id,
                        "server": result.get("message", "ok"),
                    },
                    indent=2,
                ),
            )
        return ToolResult(success=False, output="", error=result.get("error", "Install failed"))

    def _authorize(self, conn_id: str, credentials: dict) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for authorize")
        # Retrieve the connection to get the server key
        conn = self._manager.get_connection(conn_id)
        if not conn:
            return ToolResult(success=False, output="", error=f"Connection not found: {conn_id}")
        creds = dict(credentials)
        result = self._manager._store_credentials(conn.server, creds)
        if result.get("success"):
            self._save()
            return ToolResult(
                success=True,
                output=json.dumps({"action": "authorized", "id": conn_id}, indent=2),
            )
        return ToolResult(
            success=False,
            output="",
            error=result.get("message", "Authorization failed"),
        )

    def _connect(self, conn_id: str) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for connect")
        result = self._manager.connect(conn_id)
        if result.get("success"):
            self._save()
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"action": "connected", "id": conn_id, "server": result.get("message", "ok")},
                    indent=2,
                ),
            )
        return ToolResult(success=False, output="", error=result.get("error", "Connect failed"))

    def _disconnect(self, conn_id: str) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for disconnect")
        result = self._manager.disconnect(conn_id)
        if result.get("success"):
            self._save()
            return ToolResult(
                success=True,
                output=json.dumps({"action": "disconnected", "id": conn_id}, indent=2),
            )
        return ToolResult(success=False, output="", error=result.get("error", "Disconnect failed"))

    def _list_tools(self, conn_id: str) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for list_tools")
        result = self._manager.list_tools(conn_id)
        if result.get("success"):
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"action": "tools", "id": conn_id, "tools": result.get("tools", [])},
                    indent=2,
                ),
            )
        return ToolResult(success=False, output="", error=result.get("error", "List tools failed"))

    def _call_tool(self, conn_id: str, tool_name: str, arguments: dict) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for call_tool")
        if not tool_name:
            return ToolResult(success=False, output="", error="tool_name required for call_tool")
        result = self._manager.call_tool(conn_id, tool_name, arguments)
        if result.get("success"):
            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "action": "tool_call",
                        "id": conn_id,
                        "tool": tool_name,
                        "result": result.get("result", {}),
                    },
                    indent=2,
                ),
            )
        return ToolResult(success=False, output="", error=result.get("error", "Tool call failed"))

    def _export_tools(self, conn_id: str, tool_names: list[str]) -> ToolResult:
        if not conn_id:
            return ToolResult(success=False, output="", error="ID required for export_tools")
        from elara.tools.registry import ToolRegistry

        registry = ToolRegistry()
        result = self._manager.export_tools(conn_id, tool_names, registry=registry)
        if not result.get("success"):
            return ToolResult(success=False, output="", error=result.get("error", "Export tools failed"))
        proxy_names = result.get("proxy_tools", [])
        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "exported",
                    "id": conn_id,
                    "proxy_tools": proxy_names,
                    "registered_in_registry": len(proxy_names) > 0,
                },
                indent=2,
            ),
        )

    # ------------------------------------------------------------------
    # Catalog helper
    # ------------------------------------------------------------------
    def _get_catalog_server(self, server_name: str):
        for s in MCP_CATALOG:
            if s.name == server_name.lower():
                return s
        return None
