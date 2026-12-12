import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, AsyncIterator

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

    async def generate_stream(
        self,
        request: BrainRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        """Compatibility stream for legacy providers.

        Providers should override this method to yield native incremental
        chunks. The default keeps existing providers and integrations working
        by running their synchronous generate method off the event loop and
        emitting its completed response as one chunk.
        """
        if cancel_event is not None and cancel_event.is_set():
            raise asyncio.CancelledError

        response = await asyncio.to_thread(self.generate, request)

        if cancel_event is not None and cancel_event.is_set():
            raise asyncio.CancelledError

        if response.content:
            yield response.content
