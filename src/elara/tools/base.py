from dataclasses import dataclass
from typing import Any

from elara.tools.schema import ToolSchema


@dataclass(frozen=True)
class ToolResult:
    success: bool
    output: str
    error: str | None = None


class Tool:
    name: str = ""
    description: str = ""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
        )

    def execute(self, **arguments: Any) -> ToolResult:
        raise NotImplementedError
