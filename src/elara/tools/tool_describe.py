"""ToolDescribeTool - Fetch schema, constraints, permissions, and risk level for a tool."""

from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.registry import ToolRegistry
from elara.tools.schema import ToolParameter, ToolSchema
from elara.tools.safety_policy import ToolSafetyPolicy


class ToolDescribeTool(Tool):
    name = "tool_describe"
    description = "Get detailed schema, constraints, permissions, and risk level for a specific tool by name."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="tool_name",
                    type="string",
                    description="Exact name of the tool to describe (e.g., 'web_search', 'file_read').",
                    required=True,
                ),
            ),
        )

    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self._registry = registry
        self._safety_policy = ToolSafetyPolicy()

    def set_registry(self, registry: ToolRegistry) -> None:
        self._registry = registry

    def execute(self, tool_name: str = "", **arguments: Any) -> ToolResult:
        if not tool_name.strip():
            return ToolResult(
                success=False,
                output="",
                error="Tool name cannot be empty",
            )

        if self._registry is None:
            return ToolResult(
                success=False,
                output="",
                error="Tool registry not configured",
            )

        tool = self._registry.get(tool_name)
        if tool is None:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown tool: {tool_name}",
            )

        schema = tool.schema

        # Determine risk level and permissions from safety policy
        is_read_only = tool_name in self._safety_policy.READ_ONLY_TOOLS
        is_controlled_write = tool_name in self._safety_policy.CONTROLLED_WRITE_TOOLS
        is_restricted = tool_name in self._safety_policy.RESTRICTED_TOOLS

        if is_restricted:
            risk_level = "high"
            permissions = ["restricted", "requires_explicit_approval"]
        elif is_controlled_write:
            risk_level = "medium"
            permissions = ["controlled_write", "requires_approval"]
        elif is_read_only:
            risk_level = "low"
            permissions = ["read_only"]
        else:
            risk_level = "unknown"
            permissions = ["unclassified"]

        # Build parameter details
        parameters = []
        for param in schema.parameters:
            parameters.append(
                {
                    "name": param.name,
                    "type": param.type,
                    "description": param.description,
                    "required": param.required,
                }
            )

        import json

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "name": schema.name,
                    "description": schema.description,
                    "parameters": parameters,
                    "risk_level": risk_level,
                    "permissions": permissions,
                    "constraints": {
                        "read_only": is_read_only,
                        "controlled_write": is_controlled_write,
                        "restricted": is_restricted,
                    },
                },
                indent=2,
            ),
        )