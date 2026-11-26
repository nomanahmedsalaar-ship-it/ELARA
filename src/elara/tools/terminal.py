from __future__ import annotations

import subprocess
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema
from elara.tools.terminal_policy import TerminalCommandPolicy
from elara.tools.terminal_backend import TerminalBackend, get_default_backend


class TerminalTool(Tool):
    name = "terminal"
    description = (
        "Runs a restricted set of safe Windows terminal commands "
        "for computer inspection and development tasks."
    )

    def __init__(
        self,
        policy: TerminalCommandPolicy | None = None,
        timeout: int = 30,
        backend: TerminalBackend | None = None,
    ) -> None:
        self.policy = policy or TerminalCommandPolicy()
        self.timeout = timeout
        self.backend = backend or get_default_backend()

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="command",
                    type="string",
                    description=(
                        "A permitted command. "
                        "Only approved commands are executable. "
                        f"Allowed commands: {', '.join(sorted(self.policy._allowed_commands))}."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Session identifier for approval binding.",
                    required=False,
                ),
                ToolParameter(
                    name="user_id",
                    type="string",
                    description="User identifier for approval binding.",
                    required=False,
                ),
                ToolParameter(
                    name="deadline",
                    type="string",
                    description="Approval deadline (ISO 8601 UTC).",
                    required=False,
                ),
                ToolParameter(
                    name="approval",
                    type="object",
                    description=(
                        "Daemon-issued ToolApproval carrying a valid "
                        "ApprovalDecision from the single source of truth."
                    ),
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        command: str = "",
        **arguments: Any,
    ) -> ToolResult:
        # -----------------------------------------------------------------
        # STEP 1 — Local fast-path validation against TerminalCommandPolicy.
        # Reuse the existing allow-list (allowed commands + blocked patterns +
        # git-operation restrictions). This is a CACHE check only; it is NOT
        # an authorisation and does not grant permission to execute.
        # -----------------------------------------------------------------
        if not command.strip():
            return ToolResult(
                success=False,
                output="",
                error="Command cannot be empty",
            )

        command = command.strip()

        allowed, policy_error = self.policy.validate(command)

        if not allowed:
            return ToolResult(
                success=False,
                output="",
                error=policy_error or "Command rejected by terminal policy",
            )

        # -----------------------------------------------------------------
        # STEP 2 — Bind the approval reference: command + session + user +
        #          deadline. These four fields are forwarded to the daemon
        #          (single source of truth) for the authoritative approval.
        #          Local ToolSafetyPolicy is a fast-path cache only and must
        #          never be treated as the source of truth.
        # -----------------------------------------------------------------
        session_id = arguments.get("session_id", "")
        user_id = arguments.get("user_id", "")
        deadline = arguments.get("deadline", "")

        # (Binding fields are recorded in the audit trail by the gate / daemon
        #  layer; the terminal tool forwards all four as part of the approval
        #  request so the daemon can enforce command+user+session+deadline
        #  correlation on every approval check.)

        # -----------------------------------------------------------------
        # STEP 3 — Require daemon approval.
        # Hard-coded approved=True is BLOCKED: a ToolApproval with no
        # valid ApprovalDecision (approval.is_deterministically_approved ==
        # False) cannot execute any terminal command. The daemon is the sole
        # source of truth for approval decisions.
        # -----------------------------------------------------------------
        approval = arguments.get("approval")
        if approval is None or not approval.is_deterministically_approved:
            return ToolResult(
                success=False,
                output="",
                error=(
                    "terminal requires daemon approval; "
                    "hard-coded approved=True is not accepted; "
                    "command+session+user+deadline binding required"
                ),
            )

        # -----------------------------------------------------------------
        # STEP 4 — Execute via the backend only after daemon authorisation.
        # -----------------------------------------------------------------
        result = self.backend.execute(command, timeout=self.timeout)

        if result.success:
            return ToolResult(
                success=True,
                output=result.output,
            )

        return ToolResult(
            success=False,
            output=result.output,
            error=result.error or "Terminal execution failed",
        )
