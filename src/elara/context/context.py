from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from elara.brain import BrainRequest
from elara.identity import ElaraIdentity
from elara.personality import ElaraPersonality
from elara.state import ElaraState

if TYPE_CHECKING:
    from elara.execution.feedback import ExecutionFeedback


@dataclass(frozen=True)
class ContextSnapshot:
    message: str
    task_type: str = "normal_chat"
    memory_context: str = ""
    tool_context: str = ""
    tool_protocol: str = ""
    identity_context: str = ""
    personality_context: str = ""
    state_context: str = ""
    execution_feedback: "ExecutionFeedback | None" = None
    conversation_history: list[tuple[str, str]] = field(default_factory=list)


class ContextEngine:
    def build(
        self,
        message: str,
        task_type: str = "normal_chat",
        memory_context: str = "",
        tool_context: str = "",
        tool_protocol: str = "",
        identity: ElaraIdentity | None = None,
        personality: ElaraPersonality | None = None,
        state: ElaraState | None = None,
        execution_feedback: "ExecutionFeedback | None" = None,
        conversation_history: list[tuple[str, str]] | None = None,
    ) -> ContextSnapshot:
        identity_context = ""
        personality_context = ""
        state_context = ""

        if identity is not None:
            identity_context = (
                f"Name: {identity.name}\n"
                f"Gender: {identity.gender}\n"
                f"Creator: {identity.creator}\n"
                f"Role: {identity.role}\n"
                f"Mission: {identity.mission}\n"
                f"Wake word: {identity.wake_word}"
            )

        if personality is not None:
            personality_context = personality.describe()

        if state is not None:
            state_context = (
                f"Online: {state.online}\n"
                f"Mode: {state.mode}\n"
                f"Active task: {state.active_task or 'none'}"
            )

        return ContextSnapshot(
            message=message.strip(),
            task_type=task_type.strip().lower(),
            memory_context=memory_context.strip(),
            tool_context=tool_context.strip(),
            tool_protocol=tool_protocol.strip(),
            identity_context=identity_context.strip(),
            personality_context=personality_context.strip(),
            state_context=state_context.strip(),
            execution_feedback=execution_feedback,
            conversation_history=conversation_history or [],
        )

    def build_request(
        self,
        message: str,
        task_type: str = "normal_chat",
        memory_context: str = "",
        tool_context: str = "",
        tool_protocol: str = "",
        identity: ElaraIdentity | None = None,
        personality: ElaraPersonality | None = None,
        state: ElaraState | None = None,
        execution_feedback: "ExecutionFeedback | None" = None,
        conversation_history: list[tuple[str, str]] | None = None,
    ) -> BrainRequest:
        context = self.build(
            message=message,
            task_type=task_type,
            memory_context=memory_context,
            tool_context=tool_context,
            tool_protocol=tool_protocol,
            identity=identity,
            personality=personality,
            state=state,
            execution_feedback=execution_feedback,
            conversation_history=conversation_history,
        )

        return BrainRequest(
            message=context.message,
            task_type=context.task_type,
            memory_context=context.memory_context,
            tool_context=context.tool_context,
            tool_protocol=context.tool_protocol,
            identity_context=context.identity_context,
            personality_context=context.personality_context,
            state_context=context.state_context,
            execution_feedback=context.execution_feedback,
            conversation_history=context.conversation_history,
        )
