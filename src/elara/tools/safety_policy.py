from __future__ import annotations

from typing import Any

from elara.tools.approval import ToolApproval
from elara.tools.base import Tool


class ToolSafetyPolicy:
    """Central policy for deciding whether a tool may execute."""

    READ_ONLY_TOOLS = frozenset(
        {
            "calculator",
            "file_read",
            "file_list",
            "file_search",
            "file_info",
        }
    )

    CONTROLLED_WRITE_TOOLS = frozenset(
        {
            "file_edit",
            "file_delete",
            "file_move",
        }
    )

    RESTRICTED_TOOLS = frozenset(
        {
            "terminal",
        }
    )

    def validate(
        self,
        tool: Tool,
        arguments: dict[str, Any],
        approval: ToolApproval | None = None,
    ) -> tuple[bool, str | None]:
        if tool.name in self.READ_ONLY_TOOLS:
            return True, None

        if tool.name in self.CONTROLLED_WRITE_TOOLS:
            return self._validate_controlled_write(
                tool,
                arguments,
                approval,
            )

        if tool.name in self.RESTRICTED_TOOLS:
            return self._validate_restricted_tool(
                tool,
                arguments,
            )

        return False, f"Tool not approved by safety policy: {tool.name}"

    def _validate_controlled_write(
        self,
        tool: Tool,
        arguments: dict[str, Any],
        approval: ToolApproval | None,
    ) -> tuple[bool, str | None]:
        if not arguments:
            if tool.name == "file_edit":
                return False, "File edit requires arguments"
            if tool.name == "file_move":
                return False, "File move requires arguments"
            if tool.name == "file_delete":
                return False, "File deletion requires arguments"
            return False, f"{tool.name} requires arguments"

        if approval is not None:
            if approval.tool_name != tool.name:
                return False, "Approval does not match requested tool"

            if approval.approved is not True:
                return False, f"{tool.name} requires explicit approval"

        if tool.name == "file_move":
            if arguments.get("confirm") is not True:
                return False, "File move requires explicit confirmation"

        if tool.name == "file_delete":
            if arguments.get("confirm") is not True:
                return False, "File deletion requires explicit confirmation"

        return True, None

    def _validate_restricted_tool(
        self,
        tool: Tool,
        arguments: dict[str, Any],
    ) -> tuple[bool, str | None]:
        if tool.name == "terminal":
            command = arguments.get("command")

            if not isinstance(command, str) or not command.strip():
                return False, "Terminal command is required"

            return True, None

        return False, f"Restricted tool not approved: {tool.name}"
