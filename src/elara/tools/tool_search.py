"""ToolSearchTool - Dynamic tool discovery by capability/task keywords."""

from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.registry import ToolRegistry
from elara.tools.schema import ToolParameter, ToolSchema


class ToolSearchTool(Tool):
    name = "tool_search"
    description = "Search registered tools by capability or task keywords. Returns tool names and descriptions matching the query."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="query",
                    type="string",
                    description="Keywords describing the capability or task (e.g., 'web search', 'file read', 'calculate').",
                    required=True,
                ),
                ToolParameter(
                    name="limit",
                    type="integer",
                    description="Maximum number of results to return (default 10).",
                    required=False,
                ),
            ),
        )

    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self._registry = registry

    def set_registry(self, registry: ToolRegistry) -> None:
        self._registry = registry

    def execute(self, query: str = "", limit: int = 10, **arguments: Any) -> ToolResult:
        if not query.strip():
            return ToolResult(
                success=False,
                output="",
                error="Query cannot be empty",
            )

        if self._registry is None:
            return ToolResult(
                success=False,
                output="",
                error="Tool registry not configured",
            )

        limit = max(1, min(int(limit), 50))

        # Simple keyword matching against tool name and description
        query_lower = query.lower()
        query_terms = query_lower.split()

        matches: list[dict[str, Any]] = []
        for tool in self._registry.list():
            name_match = any(term in tool.name.lower() for term in query_terms)
            desc_match = any(term in tool.description.lower() for term in query_terms)
            if name_match or desc_match:
                matches.append(
                    {
                        "name": tool.name,
                        "description": tool.description,
                    }
                )
                if len(matches) >= limit:
                    break

        import json

        return ToolResult(
            success=True,
            output=json.dumps(
                {"query": query, "matches": matches, "count": len(matches)},
                indent=2,
            ),
        )