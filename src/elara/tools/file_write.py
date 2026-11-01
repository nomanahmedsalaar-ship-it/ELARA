from __future__ import annotations

from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class FileWriteTool(Tool):
    name = "file_write"
    description = (
        "Overwrites full file content inside the ELARA development workspace. "
        "Creates parent directories if they do not exist."
    )

    def __init__(
        self,
        workspace: str | Path = ".",
        max_bytes: int = 1_000_000,
    ) -> None:
        self.workspace = Path(workspace).resolve()
        self.max_bytes = max_bytes

        if self.max_bytes < 1:
            raise ValueError("max_bytes must be at least 1")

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
                        "Path to the file, relative to the ELARA "
                        "development workspace."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="content",
                    type="string",
                    description="Complete text content to write.",
                    required=True,
                ),
            ),
        )

    def execute(
        self,
        path: str = "",
        content: str = "",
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

        if target.exists() and not target.is_file():
            return ToolResult(
                success=False,
                output="",
                error=f"Path is not a file: {path}",
            )

        encoded_content = content.encode("utf-8")

        if len(encoded_content) > self.max_bytes:
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"Content exceeds maximum allowed size "
                    f"({self.max_bytes} bytes)"
                ),
            )

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                content,
                encoding="utf-8",
            )
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Unable to write file: {exc}",
            )

        return ToolResult(
            success=True,
            output=f"File written successfully: {path}",
        )
