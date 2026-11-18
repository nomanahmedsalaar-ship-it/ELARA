import json
import re
from typing import Any

from elara.tools.decision import ToolDecision


class ToolDecisionParser:
    def parse(self, content: str) -> ToolDecision:
        if not content.strip():
            raise ValueError("Brain response cannot be empty")

        normalized = content.strip()

        # Try to extract JSON from markdown code fences anywhere in response
        json_blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", normalized, re.DOTALL)
        for block in json_blocks:
            try:
                data: Any = json.loads(block.strip())
                return self._parse_json(data)
            except json.JSONDecodeError:
                continue

        # Also handle full response wrapped in markdown
        if normalized.startswith("```") and normalized.endswith("```"):
            lines = normalized.splitlines()
            if len(lines) >= 3:
                normalized = "\n".join(lines[1:-1]).strip()

        try:
            data: Any = json.loads(normalized)
            return self._parse_json(data)
        except json.JSONDecodeError:
            pass

        xml_decision = self._parse_xml_format(normalized)
        if xml_decision:
            return xml_decision

        raise ValueError("Brain response must be valid JSON or XML function call format")

    def _parse_json(self, data: Any) -> ToolDecision:
        if not isinstance(data, dict):
            raise ValueError("Brain decision must be a JSON object")
        action = data.get("action")
        if action not in {"tool", "response"}:
            raise ValueError("Brain decision action must be tool or response")
        if action == "response":
            message = data.get("message")
            if not isinstance(message, str) or not message.strip():
                raise ValueError("Response decision requires a non-empty message")
            return ToolDecision(action="response", message=message.strip())
        tool_name = data.get("tool")
        if not isinstance(tool_name, str) or not tool_name.strip():
            raise ValueError("Tool decision requires a tool name")
        arguments = data.get("arguments", {})
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be an object")
        return ToolDecision(action="tool", tool_name=tool_name, arguments=arguments)

    def _parse_xml_format(self, content: str):
        invoke_pattern = re.compile(r"<invoke[^>]*name=[\"']?([^\"'\s>]+)[\"']?[^>]*>(.*?)</invoke>", re.DOTALL)
        m = invoke_pattern.search(content)
        if not m:
            return None
        tool_name = m.group(1).strip()
        body = m.group(2)
        arguments = {}
        param_pattern = re.compile(r"<parameter[^>]*name=[\"']?([^\"'\s>]+)[\"']?[^>]*>(.*?)<\/" + "parameter>", re.DOTALL)
        for pm in param_pattern.finditer(body):
            arguments[pm.group(1).strip()] = pm.group(2).strip()
        if not arguments:
            return None
        return ToolDecision(action="tool", tool_name=tool_name, arguments=arguments)