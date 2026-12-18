import json
from urllib.request import Request

from elara.providers.outbound_http import urlopen

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.config import ElaraSettings


class MagnitudeProvider(BrainProvider):
    def __init__(self, settings: ElaraSettings) -> None:
        self.settings = settings

    def generate(self, request: BrainRequest) -> BrainResponse:
        if not self.settings.default_model:
            raise ValueError("No default model configured")

        prompt = self._build_prompt(request)

        payload_data = {
            "model": self.settings.default_model,
            "prompt": prompt,
            "stream": False,
        }

        if request.task_type == "execution_planning":
            payload_data["format"] = "json"

        payload = json.dumps(payload_data).encode("utf-8")

        http_request = Request(
            f"{self.settings.magnitude_url}/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        with urlopen(http_request, timeout=self.settings.ollama_timeout) as response:
            data = json.loads(response.read().decode("utf-8"))

        # OpenAI-compatible chat completions response format
        content = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )

        return BrainResponse(
            content=content,
            provider="magnitude",
        )

    @staticmethod
    def _build_prompt(request: BrainRequest) -> str:
        sections: list[str] = []

        if request.identity_context:
            sections.append(
                "ELARA IDENTITY:\n"
                f"{request.identity_context}"
            )

        if request.personality_context:
            sections.append(
                "ELARA PERSONALITY:\n"
                f"{request.personality_context}"
            )

        if request.state_context:
            sections.append(
                "ELARA STATE:\n"
                f"{request.state_context}"
            )

        if request.execution_feedback is not None:
            sections.append(
                "EXECUTION FEEDBACK:\n"
                f"{request.execution_feedback.format()}"
            )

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
            "Response language rule:\n"
            "Reply in concise Roman Urdu using Latin script.\n"
            "Preserve code, commands, file paths and JSON exactly.\n"
            "If the user explicitly requests an exact reply, output ONLY "
            "the exact requested text. Do not translate, explain, modify, "
            "or add anything."
        )

        sections.append(
            "User:\n"
            f"{request.message}"
        )

        return "\n\n".join(sections)
