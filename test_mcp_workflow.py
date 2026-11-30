#!/usr/bin/env python3
"""
Async test for MCP manager.
"""
import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, '/home/salaar/ELARA/src')

from elara.channels.mcp.client import MCPClientManager

async def main():
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        print(f"Workspace: {workspace}", flush=True)
        manager = MCPClientManager(workspace=workspace)
        print("Manager created", flush=True)

        # Add connection
        conn = manager.add_connection(
            name="test_filesystem",
            server="filesystem",
            transport="stdio",
            config={"directory": "/tmp"},
        )
        print(f"Added connection: {conn.id} state={conn.state}", flush=True)

        # Install
        res = manager.install(conn.id)
        print("Install:", res, flush=True)

        # Authorize
        creds = {"auth_token": "dummy123"}
        res = manager._store_credentials(conn.server, creds)
        print("Store credentials:", res, flush=True)

        # Connect
        transport = manager._create_transport(conn)
        print("Transport:", transport, flush=True)
        await manager._connect_async(conn, transport)
        print(f"Connected: {conn.id} state={conn.state}", flush=True)

        # List tools
        tools_result = manager.list_tools(conn.id)
        print("List tools:", tools_result, flush=True)
        if tools_result.get("success"):
            tools = tools_result.get("tools", [])
            print("Tools:", [t["name"] for t in tools], flush=True)

        # Call a tool
        if tools:
            tool_name = tools[0]["name"]
            print(f"Calling tool: {tool_name}", flush=True)
            call_result = manager.call_tool(conn.id, tool_name, {"path": "/tmp"})
            print("Call tool:", call_result, flush=True)

        # Export tools
        export_result = manager.export_tools(conn.id, tool_names=["list_directory"])
        print("Export tools:", export_result, flush=True)

        # Disconnect
        res = manager.disconnect(conn.id)
        print("Disconnect:", res, flush=True)

if __name__ == "__main__":
    asyncio.run(main())
