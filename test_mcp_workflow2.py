#!/usr/bin/env python3
"""
Full async test for the MCP manager using internal async methods.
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
        tools_res = await manager._list_tools_async(conn.id)
        print("List tools:", tools_res, flush=True)
        if tools_res.get("success"):
            tools = tools_res.get("tools", [])
            print("Tools:", [t["name"] for t in tools], flush=True)

        # Call a tool
        if tools:
            tool_name = tools[0]["name"]
            print(f"Calling tool: {tool_name}", flush=True)
            call_res = await manager._call_tool_async(conn.id, tool_name, {"path": "/tmp"})
            print("Call tool:", call_res, flush=True)

        # Export tools
        export_res = await manager._export_tools_async(conn.id, tool_names=["list_directory"])
        print("Export tools:", export_res, flush=True)

        # Disconnect
        res = await manager._disconnect_async(conn.id)
        print("Disconnect:", res, flush=True)

if __name__ == "__main__":
    asyncio.run(main())
