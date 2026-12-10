"""Execution bridge â€” connects execution steps to the tool executor.

This bridge NO LONGER hard-codes approval for any tool.
All approvals must come from the deterministic ApprovalManager.

If no approval is provided for a controlled tool, the safety policy
will block execution (fail closed).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from elara.execution.plan import ExecutionStep
from elara.tools.approval import ToolApproval
from elara.tools.approval_manager import ApprovalManager, ApprovalRequest
from elara.tools.base import ToolResult
from elara.tools.executor import ToolExecutor
from elara.tools.registry import ToolRegistry

if TYPE_CHECKING:
    pass


class ExecutionBridge:
    """Bridges execution steps to the tool executor.

    Parameters
    ----------
    executor:
        Executes approved tool calls.
    approval_manager:
        Optional deterministic approval manager.  When supplied, any
        controlled/restricted tool in an execution step automatically
        triggers an approval request and the bridge returns an
        ``APPROVAL_REQUIRED`` result.  The caller must then call
        :meth:`provide_approval` with the user's response before the step
        can execute.
    """

    def __init__(
        self,
        executor: ToolExecutor = field(default_factory=lambda: ToolExecutor(registry=ToolRegistry())),
        approval_manager: ApprovalManager | None = None,
    ):
        self.executor = executor
        self.approval_manager = approval_manager
        self._pending_request: ApprovalRequest | None = None
        self._pending_step: ExecutionStep | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def execute(self, step: ExecutionStep) -> ToolResult:
        """Execute *step* through the tool executor.

        Returns a :class:`ToolResult`.  For controlled/restricted tools
        with an :class:`ApprovalManager` configured, returns an
        ``APPROVAL_REQUIRED`` error result instead of executing.
        """
        if step.tool_name is None:
            return ToolResult(
                success=False,
                output="",
                error=f"Execution step has no tool: {step.id}",
            )

        arguments = dict(step.arguments)

        if self.approval_manager is not None and self._is_approval_required_tool(step.tool_name):
            target = self._extract_target(step.tool_name, arguments)
            request = self.approval_manager.create_request(
                action=step.tool_name,
                target=target,
                description=f"Approval required for {step.tool_name} on {target}",
            )
            self._pending_request = request
            self._pending_step = step
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"APPROVAL_REQUIRED:"
                    f"request_id={request.request_id}:"
                    f"action={step.tool_name}:"
                    f"target={target}"
                ),
            )

        approval: ToolApproval | None = None
        return self.executor.execute(
            tool_name=step.tool_name,
            arguments=arguments,
            approval=approval,
        )

    def execute_with_approval(
        self,
        step: ExecutionStep,
        approval: ToolApproval,
    ) -> ToolResult:
        """Execute *step* with an explicit :class:`ToolApproval`.

        Use this when the caller has already obtained a valid
        :class:`ApprovalDecision` from :class:`ApprovalManager` and
        constructed a :class:`ToolApproval` with that decision.
        """
        if step.tool_name is None:
            return ToolResult(
                success=False,
                output="",
                error=f"Execution step has no tool: {step.id}",
            )

        if self._is_approval_required_tool(step.tool_name):
            return self._guardian_approval_unavailable()

        arguments = dict(step.arguments)
        return self.executor.execute(
            tool_name=step.tool_name,
            arguments=arguments,
            approval=None,
        )

    def provide_approval(self, user_response: str) -> ToolResult:
            """Submit a user response for the pending approval request.

            Returns the execution result if the approval was granted, or an
            error result if it was denied/expired/consumed/mismatched/etc.
            """
            if self._pending_request is None or self._pending_step is None:
                return ToolResult(
                    success=False,
                    output="",
                    error="No pending approval request to provide response for",
                )

            if self._is_approval_required_tool(self._pending_step.tool_name):
                self._clear_pending()
                return self._guardian_approval_unavailable()

            request = self._pending_request
            step = self._pending_step

            approval_decision = self.approval_manager.check_approval(
                request.request_id,
                user_response,
            )

            if not approval_decision.execution_decision:
                self._clear_pending()
                return ToolResult(
                    success=False,
                    output="",
                    error=f"Approval denied: {approval_decision.reason}",
                )

            # Re-match target and action binding before execution
            target = self._extract_target(
                step.tool_name,
                dict(step.arguments),
            )

            if approval_decision.action != step.tool_name or approval_decision.target != target:
                self._clear_pending()
                return ToolResult(
                    success=False,
                    output="",
                    error="Approval target/action mismatch: approval does not match execution step",
                )

            # Check expiry
            if approval_decision.expiry_status == "expired":
                self._clear_pending()
                return ToolResult(
                    success=False,
                    output="",
                    error=f"Approval has expired: {approval_decision.reason}",
                )

            # Check replay (consumed without execution decision)
            if approval_decision.consumed_status == "consumed" and not approval_decision.execution_decision:
                self._clear_pending()
                return ToolResult(
                    success=False,
                    output="",
                    error=f"Approval replay detected: request {approval_decision.request_id} was already consumed",
                )

            approval = ToolApproval(
                tool_name=step.tool_name,
                approved=True,
                approval_decision=approval_decision,
            )
            self._clear_pending()
            return self.executor.execute(
                tool_name=step.tool_name,
                arguments=dict(step.arguments),
                approval=approval,
            )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def provide_approval_for_step(
        self,
        request_id: str,
        step: ExecutionStep,
        user_response: str,
    ) -> ToolResult:
        """Consume a persisted approval request and execute its saved step."""
        if self.approval_manager is None:
            return ToolResult(
                success=False,
                output="",
                error="Approval manager is unavailable",
            )

        if step.tool_name is None:
            return ToolResult(
                success=False,
                output="",
                error=f"Execution step has no tool: {step.id}",
            )

        if self._is_approval_required_tool(step.tool_name):
            return self._guardian_approval_unavailable()

        request = self.approval_manager.get_pending_request(request_id)
        if request is None:
            return ToolResult(
                success=False,
                output="",
                error=f"No pending approval request found: {request_id}",
            )

        target = self._extract_target(
            step.tool_name,
            dict(step.arguments),
        )

        if request.action != step.tool_name or request.target != target:
            return ToolResult(
                success=False,
                output="",
                error="Approval request does not match resumed execution step",
            )

        approval_decision = self.approval_manager.check_approval(
            request_id,
            user_response,
        )

        if not approval_decision.execution_decision:
            return ToolResult(
                success=False,
                output="",
                error=f"Approval denied: {approval_decision.reason}",
            )

        approval = ToolApproval(
            tool_name=step.tool_name,
            approved=True,
            approval_decision=approval_decision,
        )

        return self.execute_with_approval(step, approval)
    def _clear_pending(self):
        self._pending_request = None
        self._pending_step = None

    @staticmethod
    def _guardian_approval_unavailable() -> ToolResult:
        return ToolResult(
            success=False,
            output="",
            error=(
                "CONTROLLED_ACTION_BLOCKED: Guardian-backed human approval "
                "is not available; no controlled action was executed."
            ),
        )

    def _is_approval_required_tool(self, tool_name: str) -> bool:
        if tool_name is None:
            return False
        from elara.tools.safety_policy import ToolSafetyPolicy

        policy = ToolSafetyPolicy()
        return (
            tool_name in policy.CONTROLLED_WRITE_TOOLS
            or tool_name in policy.RESTRICTED_TOOLS
        )

    def _extract_target(self, tool_name: str, arguments: dict) -> str:
        if tool_name in ("file_edit", "file_delete"):
            return arguments.get("path", "unknown target")
        if tool_name == "file_move":
            return arguments.get("source", "unknown target")
        if tool_name == "terminal":
            cmd = arguments.get("command", "unknown command")
            return cmd[:120] if isinstance(cmd, str) else "unknown command"
        return "unknown target"


__all__ = ["ExecutionBridge"]
