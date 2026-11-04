from typing import Any

from google import genai

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.config import ElaraSettings


class GeminiProvider(BrainProvider):
    def __init__(
        self,
        settings: ElaraSettings,
        client: Any | None = None,
    ) -> None:
        self.settings = settings

        if not settings.gemini_api_key:
            raise ValueError("Gemini API key is required")

        self.client = client or genai.Client(
            api_key=settings.gemini_api_key,
        )

    def generate(self, request: BrainRequest) -> BrainResponse:
        prompt = self._build_prompt(request)

        response = self.client.models.generate_content(
            model=self.settings.gemini_model,
            contents=prompt,
        )

        content = getattr(response, "text", None)

        if not content:
            raise RuntimeError("Gemini returned an empty response")

        return BrainResponse(
            content=content,
            provider="gemini",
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
            "Preserve code, commands, file paths and JSON exactly."
        )

        sections.append(
            "User:\n"
            f"{request.message}"
        )

        return "\n\n".join(sections)
