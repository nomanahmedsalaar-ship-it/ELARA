import json
from urllib.request import Request, urlopen

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.config import ElaraSettings


class OllamaProvider(BrainProvider):
    def __init__(self, settings: ElaraSettings) -> None:
        self.settings = settings

    def generate(self, request: BrainRequest) -> BrainResponse:
        if not self.settings.default_model:
            raise ValueError("No default model configured")

        sections: list[str] = []

        if request.tool_protocol:
            sections.append(request.tool_protocol)

        if request.memory_context:
            sections.append(
                "Relevant memory:\n"
                f"{request.memory_context}"
            )

        if request.tool_context:
            sections.append(
                "Available tools:\n"
                f"{request.tool_context}"
            )

        sections.append(
            "User:\n"
            f"{request.message}"
        )

        prompt = "\n\n".join(sections)

        payload = json.dumps(
            {
                "model": self.settings.default_model,
                "prompt": prompt,
                "stream": False,
            }
        ).encode("utf-8")

        http_request = Request(
            f"{self.settings.ollama_url}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        with urlopen(http_request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))

        return BrainResponse(
            content=data["response"],
            provider="ollama",
        )
