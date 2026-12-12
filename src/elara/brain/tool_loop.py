import asyncio
import threading
from dataclasses import dataclass
from typing import Any

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.execution.context import ExecutionContext
from elara.log import get_logger
from elara.tools.decision_service import ToolDecisionService


class ToolLoopCancelled(RuntimeError):
    """Raised when a tool loop is stopped at a safe operation boundary."""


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
        self.logger = get_logger("elara.tool_loop")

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

    @staticmethod
    def _raise_if_cancelled(cancel_event: threading.Event | None) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise ToolLoopCancelled("Tool loop cancelled before the next operation")

    def run(
        self,
        request: BrainRequest,
        cancel_event: threading.Event | None = None,
    ) -> ToolLoopResult:
            self._raise_if_cancelled(cancel_event)
            self.logger.info("ToolCallingLoop.run started")
            response = self.brain.generate(request)
            self.logger.info("Initial brain response: %s", response.content[:200])
            tool_calls = 0
            context = ExecutionContext()
            failed_decisions: set[
                tuple[str | None, tuple[tuple[str, str], ...]]
            ] = set()
            protected_action_blocked = False

            while tool_calls < self.max_tool_calls:
                self._raise_if_cancelled(cancel_event)
                try:
                    decision = self.decision_service.adapter.parse(response)
                    self.logger.info("Parsed decision: action=%s tool=%s", decision.action, decision.tool_name)
                except ValueError as e:
                    self.logger.warning("Parse failed: %s", e)
                    return ToolLoopResult(
                        response=response,
                        tool_calls=tool_calls,
                    )

                if decision.is_response:
                    self.logger.info("Final response decision")
                    if protected_action_blocked:
                        return ToolLoopResult(
                            response=BrainResponse(
                                content=(
                                    "I couldn't complete the requested protected action "
                                    "because Guardian-backed human approval is unavailable. "
                                    "No protected action was executed."
                                ),
                                provider="elara",
                            ),
                            tool_calls=tool_calls,
                        )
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
                    self.logger.warning("Failed decision repeated, stopping")
                    return ToolLoopResult(
                        response=response,
                        tool_calls=tool_calls,
                    )

                self._raise_if_cancelled(cancel_event)
                if request.authenticated_user_id is None:
                    result = self.decision_service.run_decision(resolved_decision)
                else:
                    result = self.decision_service.run_decision(
                        resolved_decision,
                        user_id=request.authenticated_user_id,
                        session_id=request.authenticated_session_id,
                    )
                tool_calls += 1
                self.logger.info("Tool %s executed: success=%s", resolved_decision.tool_name, result.success if result else None)

                if result is None:
                    self.logger.warning("Tool returned None")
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
                    error_text = (result.error or "").lower()
                    if (
                        "controlled_action_blocked" in error_text
                        or "requires daemon approval" in error_text
                    ):
                        protected_action_blocked = True
                        return ToolLoopResult(
                            response=BrainResponse(
                                content=(
                                    "I couldn't complete the requested protected action "
                                    "because Guardian-backed human approval is unavailable. "
                                    "No protected action was executed."
                                ),
                                provider="elara",
                            ),
                            tool_calls=tool_calls,
                        )

                self._raise_if_cancelled(cancel_event)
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
                    authenticated_user_id=request.authenticated_user_id,
                    authenticated_session_id=request.authenticated_session_id,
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

                self.logger.info("Follow-up request sent to brain")
                response = self.brain.generate(follow_up)
                self.logger.info("Follow-up response: %s", response.content[:200])

            self.logger.warning("Max tool calls (%d) reached", self.max_tool_calls)
            return ToolLoopResult(
                response=response,
                tool_calls=tool_calls,
            )
    async def run_async(
        self,
        request: BrainRequest,
        cancel_event: threading.Event | None = None,
    ) -> ToolLoopResult:
        """Run the safety-checked loop off the event loop with cooperative cancellation.

        Cancellation is observed between provider/tool operations. It cannot
        forcibly stop a synchronous provider request or tool already running,
        but it prevents the loop from starting its next operation.
        """
        cancel_event = cancel_event or threading.Event()
        worker = asyncio.create_task(asyncio.to_thread(self.run, request, cancel_event))
        try:
            return await worker
        except asyncio.CancelledError:
            cancel_event.set()
            raise
