from elara.execution.plan import ExecutionStep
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

        return self.executor.execute(
            tool_name=step.tool_name,
            arguments=arguments,
        )
