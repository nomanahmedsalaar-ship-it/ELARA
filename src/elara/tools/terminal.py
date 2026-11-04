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
            ),
        )

    def execute(
        self,
        command: str = "",
        **arguments: Any,
    ) -> ToolResult:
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
