from __future__ import annotations

from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class FileEditTool(Tool):
    name = "file_edit"
    description = (
        "Edits text files inside the ELARA development workspace. "
        "Supports complete-content writes and controlled find-and-replace edits."
    )

    def __init__(
        self,
        workspace: str | Path = ".",
        max_bytes: int = 1_000_000,
        max_replacements: int = 100,
    ) -> None:
        self.workspace = Path(workspace).resolve()
        self.max_bytes = max_bytes
        self.max_replacements = max_replacements

        if self.max_bytes < 1:
            raise ValueError("max_bytes must be at least 1")

        if self.max_replacements < 1:
            raise ValueError("max_replacements must be at least 1")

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
                    description=(
                        "Complete text content to write. "
                        "Required when find/replace are not provided."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="find",
                    type="string",
                    description=(
                        "Exact text to find for a controlled replacement edit."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="replace",
                    type="string",
                    description=(
                        "Replacement text for the exact find text."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="expected_replacements",
                    type="integer",
                    description=(
                        "Expected number of matches for find. "
                        "The edit fails if the count differs."
                    ),
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        path: str = "",
        content: str | None = None,
        find: str | None = None,
        replace: str | None = None,
        expected_replacements: int | None = None,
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

        is_replace_edit = find is not None or replace is not None

        if is_replace_edit:
            if find is None or replace is None:
                return ToolResult(
                    success=False,
                    output="",
                    error="Both find and replace are required for replacement edits",
                )

            if not find:
                return ToolResult(
                    success=False,
                    output="",
                    error="Find text cannot be empty",
                )

            if not target.exists():
                return ToolResult(
                    success=False,
                    output="",
                    error=f"File not found: {path}",
                )

            if expected_replacements is not None and expected_replacements < 1:
                return ToolResult(
                    success=False,
                    output="",
                    error="expected_replacements must be at least 1",
                )

            try:
                current = target.read_text(
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as exc:
                return ToolResult(
                    success=False,
                    output="",
                    error=f"Unable to read file: {exc}",
                )

            actual_replacements = current.count(find)

            if actual_replacements == 0:
                return ToolResult(
                    success=False,
                    output="",
                    error="Find text was not found in file",
                )

            if (
                expected_replacements is not None
                and actual_replacements != expected_replacements
            ):
                return ToolResult(
                    success=False,
                    output="",
                    error=(
                        "Replacement count mismatch: "
                        f"expected {expected_replacements}, "
                        f"found {actual_replacements}"
                    ),
                )

            if actual_replacements > self.max_replacements:
                return ToolResult(
                    success=False,
                    output="",
                    error=(
                        "Replacement count exceeds maximum allowed "
                        f"({self.max_replacements})"
                    ),
                )

            updated = current.replace(find, replace)

            if len(updated.encode("utf-8")) > self.max_bytes:
                return ToolResult(
                    success=False,
                    output="",
                    error=(
                        f"Content exceeds maximum allowed size "
                        f"({self.max_bytes} bytes)"
                    ),
                )

            try:
                target.write_text(
                    updated,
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
                output=(
                    f"File edited successfully: {path} "
                    f"({actual_replacements} replacement"
                    f"{'' if actual_replacements == 1 else 's'})"
                ),
            )

        if content is None:
            return ToolResult(
                success=False,
                output="",
                error="File content cannot be empty",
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
