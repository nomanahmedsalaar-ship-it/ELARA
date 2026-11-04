from __future__ import annotations

from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult


class FileDeleteTool(Tool):
    name = "file_delete"
    description = "Safely delete a single file inside the ELARA workspace."

    MAX_PATH_LENGTH = 4096

    PROTECTED_PARTS = frozenset(
        {
            ".git",
            ".venv",
            "__pycache__",
        }
    )

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def execute(
        self,
        path: str = "",
        confirm: bool = False,
        **arguments: Any,
    ) -> ToolResult:
        if not path.strip():
            return ToolResult(
                success=False,
                output="",
                error="File path cannot be empty",
            )

        if len(path) > self.MAX_PATH_LENGTH:
            return ToolResult(
                success=False,
                output="",
                error="File path is too long",
            )

        if confirm is not True:
            return ToolResult(
                success=False,
                output="",
                error="File deletion requires explicit confirmation",
            )

        target = (self.workspace / path).resolve()

        try:
            target.relative_to(self.workspace)
        except ValueError:
            return ToolResult(
                success=False,
                output="",
                error="Path is outside the workspace",
            )

        relative_parts = target.relative_to(self.workspace).parts

        if any(part in self.PROTECTED_PARTS for part in relative_parts):
            return ToolResult(
                success=False,
                output="",
                error="Protected path cannot be deleted",
            )

        if not target.exists():
            return ToolResult(
                success=False,
                output="",
                error=f"File not found: {path}",
            )

        if target.is_dir():
            return ToolResult(
                success=False,
                output="",
                error="Directories cannot be deleted by FileDeleteTool",
            )

        try:
            target.unlink()
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"File deletion failed: {exc}",
            )

        return ToolResult(
            success=True,
            output=f"Deleted file: {target.relative_to(self.workspace)}",
        )
