from dataclasses import dataclass


@dataclass(frozen=True)
class ToolProtocol:
    def instructions(self) -> str:
        return (
            "You are ELARA's reasoning brain.\n"
            "You can either return a normal response decision or request a tool.\n\n"
            "When no tool is required, return exactly this JSON shape:\n"
            '{"action":"response"}\n\n'
            "When a tool is required, return exactly this JSON shape:\n"
            '{"action":"tool","tool":"TOOL_NAME","arguments":{}}\n\n'
            "Rules:\n"
            "- Return valid JSON only.\n"
            "- Do not use Markdown code fences.\n"
            "- Do not add explanations outside the JSON object.\n"
            "- Only request tools listed as available.\n"
            "- Include all required tool arguments.\n"
            "- Do not invent tool names or arguments."
        )

    def build(self, tool_context: str = "") -> str:
        parts = [self.instructions()]

        if tool_context:
            parts.append(
                "Available tools:\n"
                f"{tool_context}"
            )

        return "\n\n".join(parts)
