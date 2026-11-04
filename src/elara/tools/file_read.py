from __future__ import annotations

from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class FileReadTool(Tool):
    name = "file_read"
    description = (
        "Reads a text file from the ELARA development workspace. "
        "Only existing files can be read."
    )

    def __init__(
        self,
        workspace: str | Path = ".",
        max_bytes: int = 1_000_000,
    ) -> None:
        self.workspace = Path(workspace).resolve()
        self.max_bytes = max_bytes

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="path",
                    type="string",
                    description=(
                        "Path to the text file, relative to the ELARA "
                        "development workspace."
                    ),
                    required=True,
                ),
            ),
        )

    def execute(
        self,
        path: str = "",
        **arguments: Any,
    ) -> ToolResult:
        if not path.strip():
            return ToolResult(
                success=False,
                output="",
                error="File path cannot be empty",
            )

        try:
            target = (self.workspace / path).resolve()
        except (OSError, ValueError) as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Invalid file path: {exc}",
            )

        try:
            target.relative_to(self.workspace)
        except ValueError:
            return ToolResult(
                success=False,
                output="",
                error="File path is outside the ELARA workspace",
            )

        if not target.exists():
            return ToolResult(
                success=False,
                output="",
                error=f"File not found: {path}",
            )

        if not target.is_file():
            return ToolResult(
                success=False,
                output="",
                error=f"Path is not a file: {path}",
            )

        try:
            size = target.stat().st_size
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Unable to inspect file: {exc}",
            )

        if size > self.max_bytes:
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"File exceeds maximum allowed size "
                    f"({self.max_bytes} bytes)"
                ),
            )

        try:
            content = target.read_text(
                encoding="utf-8",
                errors="replace",
            )
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Unable to read file: {exc}",
            )

        return ToolResult(
            success=True,
            output=content,
        )
