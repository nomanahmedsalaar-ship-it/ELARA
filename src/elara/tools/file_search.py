from __future__ import annotations

from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class FileSearchTool(Tool):
    name = "file_search"
    description = (
        "Searches files and text content inside the ELARA development workspace."
    )

    EXCLUDED_DIRECTORIES = {
        ".git",
        ".venv",
        "__pycache__",
    }

    def __init__(
        self,
        workspace: str | Path = ".",
        max_results: int = 100,
    ) -> None:
        self.workspace = Path(workspace).resolve()

        if max_results < 1:
            raise ValueError("max_results must be at least 1")

        self.max_results = max_results

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="query",
                    type="string",
                    description=(
                        "Text to search for in filenames and file contents."
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="path",
                    type="string",
                    description=(
                        "Directory path relative to the ELARA workspace. "
                        "Defaults to the workspace root."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="filename_only",
                    type="boolean",
                    description=(
                        "Search filenames only instead of file contents."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="max_results",
                    type="integer",
                    description=(
                        "Maximum number of matching results to return."
                    ),
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        query: str = "",
        path: str = "",
        filename_only: bool = False,
        max_results: int | None = None,
        **arguments: Any,
    ) -> ToolResult:
        search_query = query.strip()

        if not search_query:
            return ToolResult(
                success=False,
                output="",
                error="Search query cannot be empty",
            )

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
                error=f"Invalid search path: {exc}",
            )

        try:
            target.relative_to(self.workspace)
        except ValueError:
            return ToolResult(
                success=False,
                output="",
                error="Search path is outside the ELARA workspace",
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

        result_limit = (
            self.max_results
            if max_results is None
            else max_results
        )

        if result_limit < 1:
            return ToolResult(
                success=False,
                output="",
                error="max_results must be at least 1",
            )

        results: list[str] = []

        for file_path in self._iter_files(target):
            if len(results) >= result_limit:
                break

            relative = file_path.relative_to(self.workspace).as_posix()

            if search_query.lower() in file_path.name.lower():
                results.append(f"[NAME] {relative}")

                if len(results) >= result_limit:
                    break

            if filename_only:
                continue

            try:
                content = file_path.read_text(
                    encoding="utf-8",
                    errors="strict",
                )
            except (OSError, UnicodeDecodeError):
                continue

            if search_query.lower() in content.lower():
                results.append(f"[CONTENT] {relative}")

        return ToolResult(
            success=True,
            output="\n".join(results),
        )

    def _iter_files(self, target: Path):
        for current_root, directories, files in self._walk(target):
            root = Path(current_root)

            for file_name in sorted(files, key=str.lower):
                yield root / file_name

    @classmethod
    def _walk(cls, target: Path):
        import os

        for current_root, directories, files in os.walk(target):
            directories[:] = [
                directory
                for directory in directories
                if directory not in cls.EXCLUDED_DIRECTORIES
            ]

            yield current_root, directories, files
