from __future__ import annotations

from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class FileMoveTool(Tool):
    name = "file_move"
    description = (
        "Safely move a single file to another location inside "
        "the ELARA workspace."
    )

    MAX_PATH_LENGTH = 4096

    PROTECTED_PARTS = frozenset(
        {
            ".git",
            ".venv",
            "__pycache__",
        }
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="source",
                    type="string",
                    description=(
                        "Path to the source file, relative to the "
                        "ELARA development workspace."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="destination",
                    type="string",
                    description=(
                        "Path to the destination file, relative to the "
                        "ELARA development workspace."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="confirm",
                    type="boolean",
                    description=(
                        "Explicit confirmation that the file should be moved."
                    ),
                    required=True,
                ),
            ),
        )

    def execute(
        self,
        source: str = "",
        destination: str = "",
        confirm: bool = False,
        **arguments: Any,
    ) -> ToolResult:
        if not source.strip():
            return ToolResult(
                success=False,
                output="",
                error="Source path cannot be empty",
            )

        if not destination.strip():
            return ToolResult(
                success=False,
                output="",
                error="Destination path cannot be empty",
            )

        if len(source) > self.MAX_PATH_LENGTH:
            return ToolResult(
                success=False,
                output="",
                error="Source path is too long",
            )

        if len(destination) > self.MAX_PATH_LENGTH:
            return ToolResult(
                success=False,
                output="",
                error="Destination path is too long",
            )

        if confirm is not True:
            return ToolResult(
                success=False,
                output="",
                error="File move requires explicit confirmation",
            )

        source_target = (self.workspace / source).resolve()
        destination_target = (self.workspace / destination).resolve()

        for target in (source_target, destination_target):
            try:
                target.relative_to(self.workspace)
            except ValueError:
                return ToolResult(
                    success=False,
                    output="",
                    error="Path is outside the workspace",
                )

        source_parts = source_target.relative_to(self.workspace).parts
        destination_parts = destination_target.relative_to(self.workspace).parts

        if any(part in self.PROTECTED_PARTS for part in source_parts):
            return ToolResult(
                success=False,
                output="",
                error="Protected source path cannot be moved",
            )

        if any(part in self.PROTECTED_PARTS for part in destination_parts):
            return ToolResult(
                success=False,
                output="",
                error="Protected destination path cannot be used",
            )

        if not source_target.exists():
            return ToolResult(
                success=False,
                output="",
                error=f"Source file not found: {source}",
            )

        if source_target.is_dir():
            return ToolResult(
                success=False,
                output="",
                error="Directories cannot be moved by FileMoveTool",
            )

        if destination_target.exists():
            return ToolResult(
                success=False,
                output="",
                error=f"Destination already exists: {destination}",
            )

        try:
            destination_target.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            source_target.rename(destination_target)
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"File move failed: {exc}",
            )

        return ToolResult(
            success=True,
            output=(
                f"File moved successfully: {source} -> {destination}"
            ),
        )
