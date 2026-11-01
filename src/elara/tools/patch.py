from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class PatchTool(Tool):
    name = "patch"
    description = (
        "Fuzzy find-and-replace for text files inside the ELARA development workspace. "
        "Attempts exact match first, then whitespace-agnostic match if exact fails."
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
                    name="find",
                    type="string",
                    description="Text to find. Exact match is tried first.",
                    required=True,
                ),
                ToolParameter(
                    name="replace",
                    type="string",
                    description="Replacement text.",
                    required=True,
                ),
                ToolParameter(
                    name="expected_replacements",
                    type="integer",
                    description=(
                        "Expected number of matches. "
                        "The edit fails if the count differs."
                    ),
                    required=False,
                ),
                ToolParameter(
                    name="strategy",
                    type="string",
                    description=(
                        "Match strategy: 'exact' (default) or 'whitespace'. "
                        "'exact' tries literal match first. "
                        "'whitespace' normalizes runs of whitespace before matching."
                    ),
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        path: str = "",
        find: str = "",
        replace: str = "",
        expected_replacements: int | None = None,
        strategy: str = "exact",
        **arguments: Any,
    ) -> ToolResult:
        if not path.strip():
            return ToolResult(
                success=False,
                output="",
                error="File path cannot be empty",
            )

        if not find:
            return ToolResult(
                success=False,
                output="",
                error="Find text cannot be empty",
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
            current = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Unable to read file: {exc}",
            )

        if strategy not in {"exact", "whitespace"}:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown strategy: {strategy}",
            )

        if strategy == "exact":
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

            return self._write_and_report(
                target, path, updated, actual_replacements
            )

        # Whitespace-agnostic strategy.
        pattern = _whitespace_pattern(find)
        matches = list(re.finditer(pattern, current))

        if not matches:
            return ToolResult(
                success=False,
                output="",
                error="Find text was not found in file",
            )

        actual_replacements = len(matches)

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

        updated = _apply_replacements(current, matches, replace)

        return self._write_and_report(
            target, path, updated, actual_replacements
        )

    def _write_and_report(
        self,
        target: Path,
        path: str,
        updated: str,
        actual_replacements: int,
    ) -> ToolResult:
        encoded = updated.encode("utf-8")
        if len(encoded) > self.max_bytes:
            return ToolResult(
                success=False,
                output="",
                error=(
                    "Content exceeds maximum allowed size "
                    f"({self.max_bytes} bytes)"
                ),
            )

        try:
            target.write_text(updated, encoding="utf-8")
        except OSError as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Unable to write file: {exc}",
            )

        return ToolResult(
            success=True,
            output=(
                f"File patched successfully: {path} "
                f"({actual_replacements} replacement"
                f"{'' if actual_replacements == 1 else 's'})"
            ),
        )


def _whitespace_pattern(find: str) -> str:
    """Build a regex that matches find with any whitespace."""
    escaped = re.escape(find)
    # Replace escaped whitespace with a flexible matcher.
    return re.sub(
        r"\\[ \t\n\r]+",
        r"\\s+",
        escaped,
    )


def _apply_replacements(
    content: str,
    matches: list[re.Match[str]],
    replacement: str,
) -> str:
    """Apply replacements from right to left to preserve offsets."""
    result = content
    for match in reversed(matches):
        start, end = match.span()
        result = result[:start] + replacement + result[end:]
    return result
