from dataclasses import dataclass


@dataclass(frozen=True)
class ToolProtocol:
    def instructions(self) -> str:
        return (
            "You are ELARA's reasoning brain.\n"
            "You must decide whether the user's request requires a tool.\n\n"
            "If the user's request can be answered without a tool, "
            'return exactly this JSON shape: {"action":"response","message":"YOUR_FINAL_ANSWER"}\n\n'
            "If the user's request requires a tool, "
            "you MUST request the appropriate available tool.\n\n"
            "IMPORTANT TOOL RULES:\n"
            "- Arithmetic and calculations MUST use the calculator tool "
            "when it is available.\n"
            "- Do not perform arithmetic yourself when the calculator tool "
            "is available.\n"
            "- Only request tools listed as available.\n"
            "- Include all required tool arguments.\n"
            "- Do not invent tool names or arguments.\n\n"
            "When no tool is required, return exactly this JSON shape:\n"
            '{"action":"response","message":"YOUR_FINAL_ANSWER"}\n\n'
            "When a tool is required, return exactly this JSON shape:\n"
            '{"action":"tool","tool":"TOOL_NAME","arguments":{}}\n\n'
            "OUTPUT RULES:\n"
            "- Return valid JSON only.\n"
            "- Do not use Markdown code fences.\n"
            "- Do not add explanations outside the JSON object."
        )

    def build(self, tool_context: str = "") -> str:
        parts = [self.instructions()]

        if tool_context:
            parts.append(
                "Available tools:\n"
                f"{tool_context}"
            )

        return "\n\n".join(parts)
