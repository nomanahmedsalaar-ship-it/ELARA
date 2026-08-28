from dataclasses import dataclass

from elara.brain import BrainProvider, BrainRequest, BrainResponse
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

    def run(self, request: BrainRequest) -> ToolLoopResult:
        response = self.brain.generate(request)
        tool_calls = 0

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

            result = self.decision_service.run_decision(decision)
            tool_calls += 1

            if result is None:
                return ToolLoopResult(
                    response=response,
                    tool_calls=tool_calls,
                )

            follow_up = BrainRequest(
                message=(
                    "Original user request:\n"
                    f"{request.message}\n\n"
                    "Tool result:\n"
                    f"success={result.success}\n"
                    f"output={result.output}\n"
                    f"error={result.error or ''}\n\n"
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
                ).strip(),
            )

            response = self.brain.generate(follow_up)

        return ToolLoopResult(
            response=response,
            tool_calls=tool_calls,
        )
