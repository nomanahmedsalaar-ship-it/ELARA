from __future__ import annotations

import subprocess
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema
from elara.tools.terminal_policy import TerminalCommandPolicy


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
    ) -> None:
        self.policy = policy or TerminalCommandPolicy()
        self.timeout = timeout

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
                        "A permitted Windows PowerShell command. "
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

        try:
            completed = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    command,
                ],
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )

            output = (completed.stdout or "").strip()
            error = (completed.stderr or "").strip()

            if completed.returncode != 0:
                return ToolResult(
                    success=False,
                    output=output,
                    error=(
                        error
                        or f"Command exited with code {completed.returncode}"
                    ),
                )

            return ToolResult(
                success=True,
                output=output,
            )

        except subprocess.TimeoutExpired:
            return ToolResult(
                success=False,
                output="",
                error=f"Command timed out after {self.timeout} seconds",
            )

        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Terminal execution failed: {exc}",
            )

