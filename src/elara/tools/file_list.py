from __future__ import annotations

from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class FileListTool(Tool):
    name = "file_list"
    description = (
        "Lists files and directories inside the ELARA development workspace."
    )

    def __init__(
        self,
        workspace: str | Path = ".",
        recursive: bool = False,
    ) -> None:
        self.workspace = Path(workspace).resolve()
        self.recursive = recursive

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
                        "Directory path relative to the ELARA "
                        "development workspace. Defaults to workspace root."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="recursive",
                    type="boolean",
                    description="Whether to list files recursively.",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        path: str = "",
        recursive: bool | None = None,
        **arguments: Any,
    ) -> ToolResult:
        relative_path = path.strip()

        try:
            target = (
                self.workspace / relative_path
                if relative_path
                else self.workspace
            ).resolve()
        except (OSError, ValueError) as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Invalid directory path: {exc}",
            )

        try:
            target.relative_to(self.workspace)
        except ValueError:
            return ToolResult(
                success=False,
                output="",
                error="Directory path is outside the ELARA workspace",
            )

        if not target.exists():
            return ToolResult(
                success=False,
                output="",
                error=f"Directory not found: {path or '.'}",
            )

        if not target.is_dir():
            return ToolResult(
                success=False,
                output="",
                error=f"Path is not a directory: {path or '.'}",
            )

        use_recursive = (
            self.recursive if recursive is None else recursive
        )

        try:
            if use_recursive:
                entries: list[Path] = []

                for current_root, directories, files in self._walk(target):
                    root = Path(current_root)

                    for directory in directories:
                        entries.append(root / directory)

                    for file_name in files:
                        entries.append(root / file_name)
            else:
                entries = list(target.iterdir())

            visible_entries = sorted(
                entries,
                key=lambda entry: (
                    0 if entry.is_dir() else 1,
                    entry.relative_to(target).as_posix().lower(),
                ),
            )
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Unable to list directory: {exc}",
            )

        lines: list[str] = []

        for entry in visible_entries:
            relative = entry.relative_to(target).as_posix()

            if entry.is_dir():
                lines.append(f"[DIR]  {relative}/")
            elif entry.is_file():
                lines.append(f"[FILE] {relative}")

        return ToolResult(
            success=True,
            output="\n".join(lines),
        )

    @staticmethod
    def _walk(target: Path):
        import os

        for current_root, directories, files in os.walk(target):
            directories[:] = [
                directory
                for directory in directories
                if directory != "__pycache__"
            ]

            yield current_root, directories, files
