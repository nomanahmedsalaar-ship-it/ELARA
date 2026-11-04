from elara.tools.decision import ToolDecision
from elara.tools.registry import ToolRegistry


class ToolDecisionValidator:
    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def validate(self, decision: ToolDecision) -> list[str]:
        errors: list[str] = []

        if decision.action == "response":
            return errors

        if decision.action != "tool":
            errors.append(
                "Invalid decision action"
            )
            return errors

        if not decision.tool_name:
            errors.append(
                "Tool decision requires a tool name"
            )
            return errors

        tool = self.registry.get(decision.tool_name)

        if tool is None:
            errors.append(
                f"Unknown tool: {decision.tool_name}"
            )
            return errors

        arguments = decision.arguments or {}

        errors.extend(
            tool.schema.validate(arguments)
        )

        return errors
