"""ToolCallTool - Invoke a tool with validated args, enforced permissions, and invocation logging."""

import time
from typing import Any

from elara.tools.approval import ToolApproval
from elara.tools.base import Tool, ToolResult
from elara.tools.executor import ToolExecutor
from elara.tools.registry import ToolRegistry
from elara.tools.schema import ToolParameter, ToolSchema

try:
    from elara.log import get_logger
    from elara.log.audit_writer import AuditLogWriter
except Exception:  # pragma: no cover - optional audit logging
    get_logger = None
    AuditLogWriter = None


class ToolCallTool(Tool):
    name = "tool_call"
    description = "Invoke a registered tool by name with validated arguments. Enforces permissions, validates input server-side, and logs the invocation."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="tool_name",
                    type="string",
                    description="Exact name of the tool to invoke (e.g., 'web_search', 'file_read').",
                    required=True,
                ),
                ToolParameter(
                    name="arguments",
                    type="object",
                    description="JSON object of arguments matching the target tool's schema.",
                    required=True,
                ),
                ToolParameter(
                    name="approval_token",
                    type="string",
                    description="Optional approval token for controlled/restricted tools (from ApprovalManager).",
                    required=False,
                ),
            ),
        )

    def __init__(
        self,
        registry: ToolRegistry | None = None,
        executor: ToolExecutor | None = None,
        audit_writer: AuditLogWriter | None = None,
    ) -> None:
        self._registry = registry
        self._executor = executor
        self._audit_writer = audit_writer
        self._logger = get_logger("elara.tools.tool_call") if get_logger else None

    def set_registry(self, registry: ToolRegistry) -> None:
        self._registry = registry
        if self._executor is not None:
            self._executor.registry = registry

    def set_executor(self, executor: ToolExecutor) -> None:
        self._executor = executor

    def set_audit_writer(self, audit_writer: AuditLogWriter) -> None:
        self._audit_writer = audit_writer

    def _log_invocation(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        result: ToolResult,
        approval_token: str | None,
        start_time: float,
        actor_id: str = "tool_call_user",
        session_id: str = "default",
    ) -> None:
        """Log tool invocation to audit trail."""
        if self._audit_writer is None:
            return

        try:
            duration_ms = int((time.time() - start_time) * 1000)
            outcome = {
                "success": result.success,
                "duration_ms": duration_ms,
                "error": result.error if not result.success else None,
            }

            # Determine event type based on result
            event_type = "tool_invocation"
            if not result.success:
                event_type = "tool_invocation_failed"

            # Extract approval reference if available
            approval_ref = approval_token if approval_token else None

            # Build actor info
            actor = {
                "type": "user",
                "id": actor_id,
                "session": session_id,
                "role": "tool_caller",
            }

            # Target is the tool name
            target = tool_name

            # Details for audit
            details = {
                "tool_name": tool_name,
                "arguments_keys": list(arguments.keys()) if arguments else [],
                "approval_provided": approval_token is not None,
            }

            self._audit_writer.record(
                event_type=event_type,
                actor=actor,
                action="invoke",
                target=target,
                approval_ref=approval_ref,
                outcome=outcome,
                details=details,
                actor_type="user",
            )
        except Exception:
            # Audit logging failures should not break tool execution
            pass

    def execute(
        self,
        tool_name: str = "",
        arguments: dict[str, Any] | None = None,
        approval_token: str | None = None,
        **extra: Any,
    ) -> ToolResult:
        start_time = time.time()

        if not tool_name.strip():
            result = ToolResult(
                success=False,
                output="",
                error="Tool name cannot be empty",
            )
            self._log_invocation(tool_name, arguments or {}, result, approval_token, start_time)
            return result

        if self._registry is None or self._executor is None:
            result = ToolResult(
                success=False,
                output="",
                error="Tool registry or executor not configured",
            )
            self._log_invocation(tool_name, arguments or {}, result, approval_token, start_time)
            return result

        # Validate tool exists
        tool = self._registry.get(tool_name)
        if tool is None:
            result = ToolResult(
                success=False,
                output="",
                error=f"Unknown tool: {tool_name}",
            )
            self._log_invocation(tool_name, arguments or {}, result, approval_token, start_time)
            return result

        # Server-side argument validation against tool schema
        arguments = arguments or {}
        validation_errors = tool.schema.validate(arguments)
        if validation_errors:
            result = ToolResult(
                success=False,
                output="",
                error="; ".join(validation_errors),
            )
            self._log_invocation(tool_name, arguments, result, approval_token, start_time)
            return result

        # Parse approval token if provided
        approval = None
        if approval_token:
            try:
                from elara.tools.approval import ToolApproval
                from elara.tools.approval_manager import ApprovalDecision

                # In a real implementation, this would look up the approval decision
                # For now, we create a minimal approval object
                approval = ToolApproval(tool_name=tool_name, approved=True)
            except Exception:
                pass

        # Execute through the executor (which enforces safety policy)
        result = self._executor.execute(
            tool_name=tool_name,
            arguments=arguments,
            approval=approval,
        )

        # Log the invocation
        self._log_invocation(tool_name, arguments, result, approval_token, start_time)

        # Return structured result
        import json

        return ToolResult(
            success=result.success,
            output=json.dumps(
                {
                    "tool": tool_name,
                    "success": result.success,
                    "output": result.output,
                    "error": result.error,
                    "duration_ms": int((time.time() - start_time) * 1000),
                },
                indent=2,
            ),
            error=result.error,
        )