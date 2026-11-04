from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class FileInfoTool(Tool):
    name = "file_info"
    description = (
        "Returns metadata about a file or directory inside the "
        "ELARA development workspace."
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
                    name="path",
                    type="string",
                    description=(
                        "File or directory path relative to the "
                        "ELARA workspace."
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
        relative_path = path.strip()

        if not relative_path:
            return ToolResult(
                success=False,
                output="",
                error="Path cannot be empty",
            )

        try:
            target = (self.workspace / relative_path).resolve()
        except (OSError, ValueError) as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Invalid path: {exc}",
            )

        try:
            target.relative_to(self.workspace)
        except ValueError:
            return ToolResult(
                success=False,
                output="",
                error="Path is outside the ELARA workspace",
            )

        if not target.exists():
            return ToolResult(
                success=False,
                output="",
                error=f"Path not found: {path}",
            )

        try:
            stat = target.stat()
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Unable to read file information: {exc}",
            )

        relative = target.relative_to(self.workspace).as_posix()

        kind = "directory" if target.is_dir() else "file"

        modified = datetime.fromtimestamp(stat.st_mtime).isoformat(
            timespec="seconds"
        )
        created = datetime.fromtimestamp(stat.st_ctime).isoformat(
            timespec="seconds"
        )

        lines = [
            f"path: {relative}",
            f"type: {kind}",
            f"size: {stat.st_size}",
            f"created: {created}",
            f"modified: {modified}",
            f"readable: {target.is_file() or target.is_dir()}",
            f"writable: {bool(stat.st_mode & 0o200)}",
        ]

        if target.is_file():
            lines.append(f"extension: {target.suffix}")

        return ToolResult(
            success=True,
            output="\n".join(lines),
        )
