from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from elara.execution.feedback import ExecutionFeedback


@dataclass(frozen=True)
class BrainRequest:
    message: str
    task_type: str = "normal_chat"
    memory_context: str = ""
    tool_context: str = ""
    tool_protocol: str = ""
    identity_context: str = ""
    personality_context: str = ""
    state_context: str = ""
    execution_feedback: "ExecutionFeedback | None" = None
    conversation_history: list[tuple[str, str]] | None = None
    # Trusted identity from the authenticated transport; never model-supplied.
    authenticated_user_id: str | None = None
    # Authenticated conversation identity; never model-supplied.
    authenticated_session_id: str | None = None


@dataclass(frozen=True)
class BrainResponse:
    content: str
    provider: str = "none"


class BrainProvider:
    def generate(self, request: BrainRequest) -> BrainResponse:
        raise NotImplementedError
