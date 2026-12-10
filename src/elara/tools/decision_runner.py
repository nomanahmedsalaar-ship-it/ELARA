"""Decision runner — validates and executes tool decisions.

Security boundary: this runner no longer hard-codes approval for any tool.
All approvals must come from the deterministic ApprovalManager.  If no
approval is provided for a controlled tool the safety policy blocks
(fail closed).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from elara.tools.approval import ToolApproval
from elara.tools.approval_manager import ApprovalManager, ApprovalRequest
from elara.tools.base import ToolResult
from elara.tools.decision import ToolDecision
from elara.tools.decision_validator import ToolDecisionValidator
from elara.tools.executor import ToolExecutor
from elara.tools.registry import ToolRegistry

if TYPE_CHECKING:
    pass


class ToolDecisionRunner:
    """Validates a tool decision and, when it passes, executes it.

    Parameters
    ----------
    validator:
        Validates tool decisions before execution.
    executor:
        Executes approved tool calls.
    approval_manager:
        Optional deterministic approval manager.  When supplied, any
        controlled/restricted tool automatically triggers an approval
        request and the runner returns an ``APPROVAL_REQUIRED`` result.
        The caller must then call :meth:`provide_approval` with the user's
        response before the tool can execute.
    """

    def __init__(
        self,
        validator: ToolDecisionValidator = field(
            default_factory=lambda: ToolDecisionValidator(registry=ToolRegistry())
        ),
        executor: ToolExecutor = field(
            default_factory=lambda: ToolExecutor(registry=ToolRegistry())
        ),
        approval_manager: ApprovalManager | None = None,
    ):
        self.validator = validator
        self.executor = executor
        self.approval_manager = approval_manager
        self._pending_request: ApprovalRequest | None = None
        self._pending_decision: ToolDecision | None = None
        self._pending_user_id: str | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(
        self,
        decision: ToolDecision,
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> ToolResult | None:
        """Validate *decision* and execute it when it passes validation.

        Returns ``None`` for plain response decisions or a :class:`ToolResult`.
        Trusted user/session identity is supplied by the authenticated transport
        and is reserved for the Guardian authorization boundary. Controlled
        actions remain blocked until that boundary is fully wired.
        """
        if decision.action == "response":
            return None

        errors = self.validator.validate(decision)
        if errors:
            return ToolResult(
                success=False,
                output="",
                error="; ".join(errors),
            )

        tool_name = decision.tool_name
        arguments = decision.arguments or {}

        if tool_name is None:
            return ToolResult(
                success=False,
                output="",
                error="Tool decision requires a tool name",
            )

        # -- fail-closed approval gate ------------------------------------
        # The legacy ApprovalManager accepts plain chat text (for example
        # "YES"). That is not a separately authenticated human approval.
        # Until Guardian's enrolled-approver protocol is wired end-to-end,
        # controlled actions must remain disabled rather than falling back
        # to the legacy text approval path.
        if self._is_controlled_tool(tool_name):
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"CONTROLLED_ACTION_BLOCKED: {tool_name}: Guardian-backed human approval "
                    "is not available; no controlled action was executed."
                ),
            )

        approval: ToolApproval | None = None
        return self.executor.execute(
            tool_name=tool_name,
            arguments=arguments,
            approval=approval,
            user_id=user_id,
        )

    def provide_approval(self, user_response: str) -> ToolResult:
        """Submit a user response for the pending approval request.

        Returns the execution result if the approval was granted, or an
        error result if it was denied/expired/consumed.
        """
        if self._pending_request is None or self._pending_decision is None:
            return ToolResult(
                success=False,
                output="",
                error="No pending approval request to provide response for",
            )

        request = self._pending_request
        decision = self._pending_decision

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

        # Build a ToolApproval from the ApprovalDecision and execute.
        # Use the manager's helper so the token is properly constructed.
        from elara.tools.approval_manager import build_tool_approval

        approval = build_tool_approval(decision.tool_name, approval_decision)
        pending_user_id = self._pending_user_id
        self._clear_pending()
        return self.executor.execute(
            tool_name=decision.tool_name,
            arguments=decision.arguments or {},
            approval=approval,
            user_id=pending_user_id,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _clear_pending(self):
        self._pending_request = None
        self._pending_decision = None
        self._pending_user_id = None

    def _is_controlled_tool(self, tool_name: str) -> bool:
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


__all__ = ["ToolDecisionRunner"]