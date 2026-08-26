import json
from typing import Any

from elara.tools.decision import ToolDecision


class ToolDecisionParser:
    def parse(self, content: str) -> ToolDecision:
        if not content.strip():
            raise ValueError("Brain response cannot be empty")

        try:
            data: Any = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("Brain response must be valid JSON") from exc

        if not isinstance(data, dict):
            raise ValueError("Brain decision must be a JSON object")

        action = data.get("action")

        if action not in {"tool", "response"}:
            raise ValueError(
                "Brain decision action must be 'tool' or 'response'"
            )

        if action == "response":
            return ToolDecision(action="response")

        tool_name = data.get("tool")

        if not isinstance(tool_name, str) or not tool_name.strip():
            raise ValueError("Tool decision requires a tool name")

        arguments = data.get("arguments", {})

        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be an object")

        return ToolDecision(
            action="tool",
            tool_name=tool_name,
            arguments=arguments,
        )
