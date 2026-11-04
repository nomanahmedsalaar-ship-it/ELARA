from dataclasses import dataclass
from typing import Any

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.execution.context import ExecutionContext
from elara.tools.decision_service import ToolDecisionService


@dataclass(frozen=True)
class ToolLoopResult:
    response: BrainResponse
    tool_calls: int = 0


class ToolCallingLoop:
    def __init__(
        self,
        brain: BrainProvider,
        decision_service: ToolDecisionService,
        max_tool_calls: int = 3,
    ) -> None:
        if max_tool_calls < 1:
            raise ValueError("max_tool_calls must be at least 1")

        self.brain = brain
        self.decision_service = decision_service
        self.max_tool_calls = max_tool_calls

    @staticmethod
    def _decision_signature(
        tool_name: str | None,
        arguments: dict[str, Any] | None,
    ) -> tuple[str | None, tuple[tuple[str, str], ...]]:
        normalized_arguments = arguments or {}

        return (
            tool_name,
            tuple(
                sorted(
                    (
                        name,
                        repr(value),
                    )
                    for name, value in normalized_arguments.items()
                )
            ),
        )

    def run(self, request: BrainRequest) -> ToolLoopResult:
        response = self.brain.generate(request)
        tool_calls = 0
        context = ExecutionContext()
        failed_decisions: set[
            tuple[str | None, tuple[tuple[str, str], ...]]
        ] = set()

        while tool_calls < self.max_tool_calls:
            try:
                decision = self.decision_service.adapter.parse(response)
            except ValueError:
                return ToolLoopResult(
                    response=response,
                    tool_calls=tool_calls,
                )

            if decision.is_response:
                return ToolLoopResult(
                    response=response,
                    tool_calls=tool_calls,
                )

            resolved_arguments = {
                name: context.resolve(value)
                for name, value in decision.arguments.items()
            }

            resolved_decision = type(decision)(
                action=decision.action,
                tool_name=decision.tool_name,
                arguments=resolved_arguments,
            )

            signature = self._decision_signature(
                resolved_decision.tool_name,
                resolved_decision.arguments,
            )

            if signature in failed_decisions:
                return ToolLoopResult(
                    response=response,
                    tool_calls=tool_calls,
                )

            result = self.decision_service.run_decision(
                resolved_decision
            )
            tool_calls += 1

            if result is None:
                return ToolLoopResult(
                    response=response,
                    tool_calls=tool_calls,
                )

            if decision.tool_name is not None:
                context.record(
                    decision.tool_name,
                    result,
                )

            if not result.success:
                failed_decisions.add(signature)

            recovery_instruction = ""
            if not result.success:
                recovery_instruction = (
                    "\n\nRECOVERY RULES:\n"
                    "- The previous tool execution FAILED.\n"
                    "- Do not blindly repeat the exact same tool operation "
                    "with the same arguments.\n"
                    "- Analyze the failure and choose a different valid "
                    "operation if recovery is possible.\n"
                    "- If recovery is not possible, return a final response "
                    "explaining the failure.\n"
                )

            follow_up = BrainRequest(
                message=(
                    "Original user request:\n"
                    f"{request.message}\n\n"
                    "Tool result:\n"
                    f"success={result.success}\n"
                    f"output={result.output}\n"
                    f"error={result.error or ''}\n"
                    f"{recovery_instruction}\n"
                    "Use the tool result to answer the original user request. "
                    "If another tool is required, request it. "
                    "Otherwise return the final response decision."
                ),
                task_type=request.task_type,
                memory_context=request.memory_context,
                tool_context=request.tool_context,
                identity_context=request.identity_context,
                personality_context=request.personality_context,
                state_context=request.state_context,
                execution_feedback=request.execution_feedback,
                tool_protocol=(
                    request.tool_protocol
                    + "\n\nPOST-TOOL RULE:\n"
                    "- The requested tool has already been executed.\n"
                    "- Use the tool result above to answer the original user request.\n"
                    "- Do not request the same tool again unless a genuinely new tool operation is required.\n"
                    '- You MUST return the final response using exactly this JSON shape: {"action":"response","message":"YOUR_FINAL_ANSWER"}'
                    + recovery_instruction
                ).strip(),
            )

            response = self.brain.generate(follow_up)

        return ToolLoopResult(
            response=response,
            tool_calls=tool_calls,
        )
