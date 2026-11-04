from elara.agents.context import AgentExecutionContext
from elara.brain import BrainProvider, BrainRequest
from elara.execution.feedback import ExecutionFeedback
from elara.execution.goal import ExecutionGoal
from elara.execution.plan import ExecutionPlan
from elara.execution.plan_parser import ExecutionPlanParser
from elara.execution.planner import ExecutionPlanner
from elara.tools.catalog import ToolCatalog


class BrainExecutionPlanner(ExecutionPlanner):
    def __init__(
        self,
        brain: BrainProvider,
        tool_catalog: ToolCatalog,
        parser: ExecutionPlanParser | None = None,
    ) -> None:
        self.brain = brain
        self.tool_catalog = tool_catalog
        self.parser = parser or ExecutionPlanParser()

    def plan(
        self,
        goal: ExecutionGoal,
        execution_feedback: ExecutionFeedback | None = None,
        agent_context: AgentExecutionContext | None = None,
    ) -> ExecutionPlan:
        tool_context = self._build_tool_context(
            self.tool_catalog.describe()
        )

        request = BrainRequest(
            message=(
                "Create an execution plan for this goal:\n"
                f"{goal.description}"
                + self._build_agent_context(agent_context)
            ),
            task_type="execution_planning",
            tool_context=tool_context,
            tool_protocol=self._build_protocol(),
            execution_feedback=execution_feedback,
        )

        response = self.brain.generate(request)

        return self.parser.parse(
            response.content,
            goal,
        )

    @staticmethod
    def _build_agent_context(
        context: AgentExecutionContext | None,
    ) -> str:
        if context is None:
            return ""

        return (
            "\n\nActive agent:\n"
            f"Name: {context.agent_name}\n"
            f"Role: {context.agent_role}\n"
            f"Capabilities: {', '.join(context.capabilities)}"
        )

    @staticmethod
    def _build_tool_context(
        tools: list[dict],
    ) -> str:
        lines: list[str] = []

        for tool in tools:
            lines.append(
                f"- {tool['name']}: {tool['description']}"
            )

            for parameter in tool.get("parameters", []):
                required = (
                    "required"
                    if parameter.get("required", False)
                    else "optional"
                )

                lines.append(
                    f"  - {parameter['name']} "
                    f"({parameter['type']}, {required}): "
                    f"{parameter['description']}"
                )

        return "\n".join(lines)

    @staticmethod
    def _build_protocol() -> str:
        return (
            "You are ELARA's execution planning brain.\n"
            "Create a plan that achieves the requested goal.\n\n"
            "Return valid JSON only.\n"
            "Do not use Markdown code fences.\n"
            "Do not add explanations outside the JSON object.\n\n"
            "The JSON must have exactly this top-level shape:\n"
            '{"steps":[...]}\n\n'
            "Each step must have:\n"
            '- "id": unique step identifier\n'
            '- "description": what the step does\n'
            '- "tool": an available tool name; never use null\n'
            '- "arguments": object containing tool arguments\n'
            '- "depends_on": array of step ids this step depends on\n\n'
            "Only use tools listed as available.\n"
            "Do not invent tools.\n"
            "Use dependencies when one step requires the result of another.\n"
            "Keep the plan as small as possible.\n"
            "Every execution step must invoke an available tool.\n"
            "Do not create tool-less steps for reporting, summarizing, or explaining results.\n"
            "If a tool call already produces the information required by the goal, "
            "do not add another tool step merely to report, format, display, or repeat that result.\n"
            "Do not use terminal commands for reporting when the preceding tool output already contains the requested result.\n\n"
            "Tool safety rules:\n"
            "- file_read is strictly read-only. Never use it to modify, overwrite, replace, delete, move, or create files.\n"
            "- file_edit is the only tool for editing file contents.\n"
            "- If a file must be inspected before editing, use file_read first and file_edit afterward.\n"
            "- Never claim that a read-only tool performed a modification.\n"
            "- Do not add mutation behavior to a read step."
        )


