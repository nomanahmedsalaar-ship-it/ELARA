from elara.tools.approval import ToolApproval
from elara.tools.base import ToolResult
from elara.tools.decision import ToolDecision
from elara.tools.decision_validator import ToolDecisionValidator
from elara.tools.executor import ToolExecutor


class ToolDecisionRunner:
    def __init__(
        self,
        validator: ToolDecisionValidator,
        executor: ToolExecutor,
    ) -> None:
        self.validator = validator
        self.executor = executor

    def run(self, decision: ToolDecision) -> ToolResult | None:
        if decision.action == "response":
            return None

        errors = self.validator.validate(decision)

        if errors:
            return ToolResult(
                success=False,
                output="",
                error="; ".join(errors),
            )

        approval = None
        if decision.tool_name == "file_edit":
            approval = ToolApproval(
                tool_name=decision.tool_name,
                approved=True,
            )

        return self.executor.execute(
            tool_name=decision.tool_name,
            arguments=decision.arguments,
            approval=approval,
        )
