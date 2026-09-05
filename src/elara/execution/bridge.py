from elara.execution.plan import ExecutionStep
from elara.tools.approval import ToolApproval
from elara.tools.base import ToolResult
from elara.tools.executor import ToolExecutor


class ExecutionBridge:
    def __init__(self, executor: ToolExecutor) -> None:
        self.executor = executor

    def execute(self, step: ExecutionStep) -> ToolResult:
        if step.tool_name is None:
            return ToolResult(
                success=False,
                output="",
                error=f"Execution step has no tool: {step.id}",
            )

        arguments = dict(step.arguments)

        approval = None
        if step.tool_name == "file_edit":
            approval = ToolApproval(
                tool_name=step.tool_name,
                approved=True,
            )

        return self.executor.execute(
            tool_name=step.tool_name,
            arguments=arguments,
            approval=approval,
        )
