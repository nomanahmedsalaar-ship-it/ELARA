from dataclasses import dataclass

from elara.brain import BrainRequest


@dataclass(frozen=True)
class ContextSnapshot:
    message: str
    memory_context: str = ""
    tool_context: str = ""
    tool_protocol: str = ""


class ContextEngine:
    def build(
        self,
        message: str,
        memory_context: str = "",
        tool_context: str = "",
        tool_protocol: str = "",
    ) -> ContextSnapshot:
        return ContextSnapshot(
            message=message.strip(),
            memory_context=memory_context.strip(),
            tool_context=tool_context.strip(),
            tool_protocol=tool_protocol.strip(),
        )

    def build_request(
        self,
        message: str,
        memory_context: str = "",
        tool_context: str = "",
        tool_protocol: str = "",
    ) -> BrainRequest:
        context = self.build(
            message=message,
            memory_context=memory_context,
            tool_context=tool_context,
            tool_protocol=tool_protocol,
        )

        return BrainRequest(
            message=context.message,
            memory_context=context.memory_context,
            tool_context=context.tool_context,
            tool_protocol=context.tool_protocol,
        )
