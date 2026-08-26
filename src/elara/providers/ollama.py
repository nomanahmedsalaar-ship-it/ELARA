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

        prompt = request.message

        if request.memory_context:
            prompt = (
                "Relevant memory:\n"
                f"{request.memory_context}\n\n"
                "User:\n"
                f"{request.message}"
            )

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
