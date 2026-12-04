"""Decision runner — validates and executes tool decisions.

Security boundary: this runner no longer hard-codes approval for any tool.
All approvals must come from the deterministic ApprovalManager.  If no
approval is provided for a controlled tool the safety policy blocks
(fail closed).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from elara.security.approval_binding import ActionBinding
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
        user_id: str | None = None,
        session_id: str | None = None,
    ):
        self.validator = validator
        self.executor = executor
        self.approval_manager = approval_manager
        # Inject these only from the authenticated session layer.
        self.user_id = user_id
        self.session_id = session_id
        self._pending_binding: ActionBinding | None = None
        self._pending_request: ApprovalRequest | None = None
        self._pending_decision: ToolDecision | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self, decision: ToolDecision) -> ToolResult | None:
        """Validate *decision* and execute it when it passes validation.

        Returns ``None`` for plain response decisions, a :class:`ToolResult`
        for executed tools, or an ``APPROVAL_REQUIRED`` error result when a
        controlled/restricted tool needs approval and an
        :class:`ApprovalManager` is configured.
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

         # Controlled actions must never fall through when trusted approval
        # authority is absent. This is an interim guard until Guardian-backed
        # human approval is integrated.
        if self._is_controlled_tool(tool_name) and self.approval_manager is None:
            return ToolResult(
                success=False,
                output="",
                error=(
                    "Approval unavailable: controlled tool execution is blocked "
                    "because no trusted approval manager is configured"
                ),
            )
        if (
            self.approval_manager is not None
            and self._is_controlled_tool(tool_name)
        ):
            if not self.user_id or not self.session_id:
                return ToolResult(
                    success=False,
                    output="",
                    error="Approval unavailable: authenticated user and session identity are required",
                )
            try:
                binding = ActionBinding.from_action(
                    user_id=self.user_id,
                    session_id=self.session_id,
                    tool_name=tool_name,
                    arguments=arguments,
                )
            except (TypeError, ValueError):
                return ToolResult(
                    success=False,
                    output="",
                    error="Approval unavailable: action arguments cannot be securely bound",
                )
            target = self._extract_target(tool_name, arguments)
            request = self.approval_manager.create_request(
                action=tool_name,
                target=target,
                description=f"Approval required for {tool_name} on {target}",
                session_id=self.session_id,
                user_id=self.user_id,
            )
            self._pending_binding = binding
            self._pending_request = request
            self._pending_decision = decision
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"APPROVAL_REQUIRED:"
                    f"request_id={request.request_id}:"
                    f"action={tool_name}:"
                    f"target={target}"
                ),
            )

        approval: ToolApproval | None = None
        return self.executor.execute(
            tool_name=tool_name,
            arguments=arguments,
            approval=approval,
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

        binding = self._pending_binding
        tool_name = decision.tool_name
        arguments = decision.arguments or {}
        if (
            binding is None
            or tool_name is None
            or not binding.matches(
                user_id=self.user_id or "",
                session_id=self.session_id or "",
                tool_name=tool_name,
                arguments=arguments,
            )
        ):
            self._clear_pending()
            return ToolResult(
                success=False,
                output="",
                error="Approval rejected: the pending action identity or arguments changed",
            )

        approval_decision = self.approval_manager.check_approval(
            request.request_id,
            user_response,
        )

        expected_target = self._extract_target(tool_name, arguments)
        if approval_decision.execution_decision and (
            approval_decision.action != tool_name
            or approval_decision.target != expected_target
            or approval_decision.user_id != self.user_id
            or approval_decision.session_id != self.session_id
        ):
            self._clear_pending()
            return ToolResult(
                success=False,
                output="",
                error="Approval rejected: approval record does not match the authenticated action context",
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
        self._clear_pending()
        return self.executor.execute(
            tool_name=decision.tool_name,
            arguments=decision.arguments or {},
            approval=approval,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _clear_pending(self):
        self._pending_binding = None
        self._pending_request = None
        self._pending_decision = None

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