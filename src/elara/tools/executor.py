from typing import Any

from elara.tools.approval import ToolApproval
from elara.tools.base import ToolResult
from elara.tools.registry import ToolRegistry
from elara.tools.safety_policy import ToolSafetyPolicy


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        safety_policy: ToolSafetyPolicy | None = None,
    ) -> None:
        self.registry = registry
        self.safety_policy = safety_policy or ToolSafetyPolicy()

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        approval: ToolApproval | None = None,
        user_id: str | None = None,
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

        # The Guardian-backed signed approval protocol is not yet wired into
        # this lowest-level executor boundary. Legacy ApprovalManager tokens
        # (including plain-text YES-derived decisions) must never authorize a
        # protected action through a direct ToolExecutor call.
        if (
            tool_name in self.safety_policy.CONTROLLED_WRITE_TOOLS
            or tool_name in self.safety_policy.RESTRICTED_TOOLS
        ):
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"CONTROLLED_ACTION_BLOCKED: {tool_name}: Guardian-backed human approval "
                    "is not available; no controlled action was executed."
                ),
            )

        # Always consult the safety policy. Unknown/unclassified tools must
        # fail closed; they must never fall through to tool.execute().
        allowed, safety_error = self.safety_policy.validate(
            tool,
            arguments,
            approval=approval,
        )
        if not allowed:
            return ToolResult(
                success=False,
                output="",
                error=safety_error or "Tool execution blocked by safety policy",
            )

        try:
            if tool_name.startswith("browser_"):
                from elara.tools.browser import browser_execution_context
                with browser_execution_context(user_id):
                    return tool.execute(**arguments)
            return tool.execute(**arguments)
        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Tool execution failed: {exc}",
            )
