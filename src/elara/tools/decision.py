from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ToolDecision:
    action: str
    tool_name: str | None = None
    arguments: dict[str, Any] | None = None
    message: str | None = None

    @property
    def is_tool_call(self) -> bool:
        return self.action == "tool"

    @property
    def is_response(self) -> bool:
        return self.action == "response"
