from dataclasses import dataclass


@dataclass(frozen=True)
class BrainRequest:
    message: str
    memory_context: str = ""
    tool_context: str = ""
    tool_protocol: str = ""


@dataclass(frozen=True)
class BrainResponse:
    content: str
    provider: str = "none"


class BrainProvider:
    def generate(self, request: BrainRequest) -> BrainResponse:
        raise NotImplementedError
