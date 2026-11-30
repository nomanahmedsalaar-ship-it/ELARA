#!/usr/bin/env python3
"""
Test script for the MCP client manager.
"""
import sys
import os
import tempfile
import json
from pathlib import Path

# Ensure we can import elara modules
sys.path.insert(0, '/home/salaar/ELARA/src')

from elara.channels.mcp.client import MCPClientManager

def main():
    # Create a temporary workspace
    with tempfile.TemporaryDirectory() as tmpdir:
        workspace = Path(tmpdir)
        print(f"Using workspace: {workspace}")

        # Instantiate manager
        manager = MCPClientManager(workspace=workspace)
        print("Manager created.")

        # Add a connection for filesystem server
        conn = manager.add_connection(
            name="test_filesystem",
            server="filesystem",
            transport="stdio",
            config={"directory": "/tmp"},
        )
        print(f"Added connection: {conn.id} - {conn.name}")
        print(f"Connection state: {conn.state}")

        # Install
        install_result = manager.install(conn.id)
        print("Install result:", install_result)

        # Authorize with dummy credentials
        creds = {"auth_token": "dummy123"}
        auth_result = manager._store_credentials(conn.server, creds)
        print("Store credentials:", auth_result)

        # Connect (this will start the MCP server via npx)
        connect_result = manager.connect(conn.id)
        print("Connect result:", connect_result)

        # List tools
        list_tools_result = manager.list_tools(conn.id)
        print("List tools result:", list_tools_result)

        # Call a tool: list_directory
        if list_tools_result.get("success"):
            tools = list_tools_result.get("tools", [])
            tool_names = [t["name"] for t in tools]
            print("Available tools:", tool_names)

            # Find list_directory tool
            dir_tool = None
            for t in tools:
                if t["name"] == "list_directory":
                    dir_tool = t
                    break
            if dir_tool:
                call_result = manager.call_tool(conn.id, "list_directory", {"path": "/tmp"})
                print("Call list_directory:", call_result)
            else:
                print("list_directory tool not found")
        else:
            print("Failed to list tools:", list_tools_result.get("error"))

        # Export tools
        export_result = manager.export_tools(conn.id, tool_names=["list_directory"])
        print("Export tools:", export_result)

        # Disconnect
        disconnect_result = manager.disconnect(conn.id)
        print("Disconnect result:", disconnect_result)

if __name__ == "__main__":
    main()
