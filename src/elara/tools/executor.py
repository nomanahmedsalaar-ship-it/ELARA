from typing import Any

from elara.tools.base import ToolResult
from elara.tools.registry import ToolRegistry


class ToolExecutor:
    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> ToolResult:
        tool = self.registry.get(tool_name)

        if tool is None:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown tool: {tool_name}",
            )

        arguments = arguments or {}

        validation_errors = tool.schema.validate(arguments)

        if validation_errors:
            return ToolResult(
                success=False,
                output="",
                error="; ".join(validation_errors),
            )

        try:
            return tool.execute(**arguments)
        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Tool execution failed: {exc}",
            )
