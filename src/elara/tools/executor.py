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
    ) -> ToolResult:
        tool = self.registry.get(tool_name)

        if tool is None:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown tool: {tool_name}",
            )

        arguments = arguments or {}

        # file_edit and terminal are approval-gated at the executor boundary.
        # Internal trusted pipelines pass an explicit ToolApproval.
        if tool.name in ("file_edit", "terminal") and approval is None:
            return ToolResult(
                success=False,
                output="",
                error=f"{tool.name} requires explicit approval",
            )

        validation_errors = tool.schema.validate(arguments)

        if validation_errors:
            return ToolResult(
                success=False,
                output="",
                error="; ".join(validation_errors),
            )

        if (
            tool.name in self.safety_policy.READ_ONLY_TOOLS
            or tool.name in self.safety_policy.CONTROLLED_WRITE_TOOLS
            or tool.name in self.safety_policy.RESTRICTED_TOOLS
        ):
            allowed, safety_error = self.safety_policy.validate(
                tool,
                arguments,
                approval=approval,
            )

            if not allowed:
                return ToolResult(
                    success=False,
                    output="",
                    error=safety_error
                    or "Tool execution blocked by safety policy",
                )

        # TerminalTool performs its own final approval-object check before
        # execution. Pass the already-validated approval through explicitly;
        # otherwise a valid approval is lost between the executor and tool.
        execution_arguments = dict(arguments)
        if tool.name == "terminal":
            execution_arguments["approval"] = approval

        try:
            return tool.execute(**execution_arguments)
        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Tool execution failed: {exc}",
            )
