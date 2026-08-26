from dataclasses import dataclass


@dataclass(frozen=True)
class BrainRequest:
    message: str


@dataclass(frozen=True)
class BrainResponse:
    content: str
    provider: str = "none"


class BrainProvider:
    def generate(self, request: BrainRequest) -> BrainResponse:
        raise NotImplementedError
