import asyncio
import json
from typing import AsyncIterator
from urllib.request import Request

from elara.providers.outbound_http import urlopen

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.config import ElaraSettings


class FreeLLMAPIProvider(BrainProvider):
    """OpenAI chat completions API provider for FreeLLMAPI and similar endpoints."""

    def __init__(self, settings: ElaraSettings) -> None:
        self.settings = settings

    def _build_http_request(self, request: BrainRequest, *, stream: bool) -> tuple[Request, int]:
        base_url = self.settings.freellm_base_url
        if not base_url:
            raise ValueError("FreeLLMAPI base URL not configured")

        model = self.settings.freellm_model
        if not model:
            raise ValueError("FreeLLMAPI model not configured")

        payload_data = {
            "model": model,
            "messages": self._build_messages(request),
            "stream": stream,
        }
        if request.task_type == "execution_planning":
            payload_data["response_format"] = {"type": "json_object"}

        headers = {"Content-Type": "application/json"}
        if self.settings.freellm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.freellm_api_key}"

        http_request = Request(
            f"{base_url}/chat/completions",
            data=json.dumps(payload_data).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        return http_request, self.settings.freellm_timeout or 180

    def generate(self, request: BrainRequest) -> BrainResponse:
        http_request, timeout = self._build_http_request(request, stream=False)
        with urlopen(http_request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))

        content = data["choices"][0]["message"]["content"]
        return BrainResponse(content=content, provider="freellm")

    async def generate_stream(
        self,
        request: BrainRequest,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        """Yield OpenAI-compatible SSE content deltas as they arrive."""
        if cancel_event is not None and cancel_event.is_set():
            raise asyncio.CancelledError

        http_request, timeout = self._build_http_request(request, stream=True)
        response = await asyncio.to_thread(urlopen, http_request, timeout=timeout)
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise asyncio.CancelledError

                line = await asyncio.to_thread(response.readline)
                if not line:
                    break

                line = line.decode("utf-8").strip()
                if not line or not line.startswith("data:"):
                    continue

                data = line[5:].strip()
                if data == "[DONE]":
                    break

                try:
                    event = json.loads(data)
                except json.JSONDecodeError:
                    continue

                choices = event.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                content = delta.get("content")
                if isinstance(content, str) and content:
                    yield content
        finally:
            await asyncio.to_thread(response.close)

    @staticmethod
    def _build_messages(request: BrainRequest) -> list[dict]:
        """Build OpenAI chat messages array from BrainRequest."""
        messages = []
        system_sections: list[str] = []

        if request.identity_context:
            system_sections.append(
                "ELARA IDENTITY:\n"
                f"{request.identity_context}"
            )

        if request.personality_context:
            system_sections.append(
                "ELARA PERSONALITY:\n"
                f"{request.personality_context}"
            )

        if request.state_context:
            system_sections.append(
                "ELARA STATE:\n"
                f"{request.state_context}"
            )

        if request.execution_feedback is not None:
            system_sections.append(
                "EXECUTION FEEDBACK:\n"
                f"{request.execution_feedback.format()}"
            )

        if request.tool_protocol:
            system_sections.append(request.tool_protocol)

        if request.memory_context:
            system_sections.append(
                "Relevant memory:\n"
                f"{request.memory_context}"
            )

        if request.tool_context:
            system_sections.append(
                "Available tools:\n"
                f"{request.tool_context}"
            )

        system_sections.append(
            "Response language rule:\n"
            "Reply in concise Roman Urdu using Latin script.\n"
            "Preserve code, commands, file paths and JSON exactly.\n"
            "If the user explicitly requests an exact reply, output ONLY "
            "the exact requested text. Do not translate, explain, modify, "
            "or add anything."
        )

        system_content = "\n\n".join(system_sections)
        messages.append({"role": "system", "content": system_content})

        if request.conversation_history:
            for role, content in request.conversation_history:
                messages.append({"role": role, "content": content})

        messages.append({"role": "user", "content": request.message})
        return messages
