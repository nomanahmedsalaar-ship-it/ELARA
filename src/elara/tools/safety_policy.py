from __future__ import annotations

from typing import Any

from elara.tools.approval import ToolApproval
from elara.tools.base import Tool


class ToolSafetyPolicy:
    """
    Central policy for deciding whether a tool may execute.

    This policy now enforces the deterministic approval gate.
    A tool requires a valid ApprovalDecision from ApprovalManager
    before it can execute — hard-coded approvals are rejected.
    """

    READ_ONLY_TOOLS = frozenset(
        {
            "calculator",
            "file_read",
            "file_list",
            "file_search",
            "file_info",
            "browser_navigate",
            "browser_extract",
            "browser_screenshot",
            "browser_scroll",
            "browser_back",
            "browser_forward",
            "browser_get_images",
            "browser_vision",
            "browser_console",
            "browser_cdp",
            "browser_session",
            "web_search",
            "web_extract",
        }
    )

    CONTROLLED_WRITE_TOOLS = frozenset(
        {
            "file_edit",
            "file_write",
            "file_delete",
            "file_move",
            "browser_click",
            "browser_type",
            "browser_press",
            "browser_exec",
            "browser_vault",
            "patch",
        }
    )

    RESTRICTED_TOOLS = frozenset(
        {
            "terminal",
        }
    )

    def _resolve_target(self, tool: Tool, arguments: dict[str, Any]) -> str:
        """Resolve the target path/identifier from tool arguments."""
        if tool.name in ("file_edit", "file_write", "file_delete"):
            return arguments.get("path", "")
        if tool.name == "file_move":
            return arguments.get("source", "")
        if tool.name == "terminal":
            cmd = arguments.get("command", "")
            return cmd[:120] if isinstance(cmd, str) else ""
        # Browser tools and others
        return arguments.get("path") or arguments.get("url") or arguments.get("target", "")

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
                approval,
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

        # Enforce deterministic approval gate.
        # A hard-coded approved=True is NOT sufficient.
        # The approval must have a valid ApprovalDecision from ApprovalManager.
        if approval is None:
            return False, f"{tool.name} requires explicit approval"

        if approval.tool_name != tool.name:
            return False, "Approval does not match requested tool"

        # Check for deterministic approval — this is the security gate.
        # Hard-coded ToolApproval(approved=True) will have
        # approval_decision=None → is_deterministically_approved=False → BLOCKED.
        if not approval.is_deterministically_approved:
            if approval.approval_decision is not None:
                decision = approval.approval_decision
                reason = decision.reason or f"{tool.name} requires explicit approval"
                return False, reason
            return False, f"{tool.name} requires explicit approval via ApprovalManager"

        # Target binding validation: compare approval.approval_decision.target to resolved path argument
        decision = approval.approval_decision
        if decision is not None:
            # Check expiry
            if decision.expiry_status == "expired":
                return False, f"Approval has expired (expired at {decision.timestamp})"

            # Check replay (consumed without execution decision)
            if decision.consumed_status == "consumed" and not decision.execution_decision:
                return False, f"Approval replay detected: request {decision.request_id} was already consumed"

            # Check target mismatch
            resolved_target = self._resolve_target(tool, arguments)
            if decision.target and resolved_target and decision.target != resolved_target:
                return False, f"Approval target mismatch: approved for '{decision.target}', requested for '{resolved_target}'"

            # Check session/user binding if present
            # (Validation requires caller context; recorded for audit)

        # Additional argument-level checks for specific tools.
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
        approval: ToolApproval | None,
    ) -> tuple[bool, str | None]:
        if tool.name == "terminal":
            command = arguments.get("command")

            if not isinstance(command, str) or not command.strip():
                return False, "Terminal command is required"

            # Enforce deterministic approval gate — identical to
            # _validate_controlled_write. A hard-coded approved=True is NOT
            # sufficient — the approval must carry a valid ApprovalDecision
            # from the ApprovalManager (B8).
            if approval is None:
                return False, "terminal requires explicit approval via ApprovalManager"

            if approval.tool_name != tool.name:
                return False, "Approval does not match requested tool"

            if not approval.is_deterministically_approved:
                if approval.approval_decision is not None:
                    decision = approval.approval_decision
                    reason = decision.reason or "terminal requires explicit approval"
                    return False, reason
                return False, "terminal requires explicit approval via ApprovalManager"

            decision = approval.approval_decision
            if decision is not None:
                if decision.expiry_status == "expired":
                    return False, f"Approval has expired (expired at {decision.timestamp})"
                if decision.consumed_status == "consumed" and not decision.execution_decision:
                    return False, f"Approval replay detected: request {decision.request_id} was already consumed"
                resolved_target = self._resolve_target(tool, arguments)
                if decision.target and resolved_target and decision.target != resolved_target:
                    return False, f"Approval target mismatch: approved for '{decision.target}', requested for '{resolved_target}'"

            return True, None

        return False, f"Restricted tool not approved: {tool.name}"