import json
from urllib.request import Request, urlopen

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.config import ElaraSettings


class FreeLLMAPIProvider(BrainProvider):
    """OpenAI chat completions API provider for FreeLLMAPI and similar endpoints."""

    def __init__(self, settings: ElaraSettings) -> None:
        self.settings = settings

    def generate(self, request: BrainRequest) -> BrainResponse:
        base_url = self.settings.freellm_base_url
        if not base_url:
            raise ValueError("FreeLLMAPI base URL not configured")

        model = self.settings.freellm_model
        if not model:
            raise ValueError("FreeLLMAPI model not configured")

        prompt_messages = self._build_messages(request)

        payload_data = {
            "model": model,
            "messages": prompt_messages,
            "stream": False,
        }

        # Request JSON format for execution_planning tasks
        if request.task_type == "execution_planning":
            payload_data["response_format"] = {"type": "json_object"}

        payload = json.dumps(payload_data).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        if self.settings.freellm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.freellm_api_key}"

        endpoint = f"{base_url}/chat/completions"
        timeout = self.settings.freellm_timeout or 180

        http_request = Request(
            endpoint,
            data=payload,
            headers=headers,
            method="POST",
        )

        with urlopen(http_request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))

        # Extract content from OpenAI chat completions response format
        content = data["choices"][0]["message"]["content"]

        return BrainResponse(
            content=content,
            provider="freellm",
        )

    @staticmethod
    def _build_messages(request: BrainRequest) -> list[dict]:
        """Build OpenAI chat messages array from BrainRequest."""
        messages = []

        # Build system message from identity, personality, state, feedback, protocol, memory, tools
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

        # Inject conversation history
        if request.conversation_history:
            for role, content in request.conversation_history:
                messages.append({"role": role, "content": content})

        # User message
        messages.append({"role": "user", "content": request.message})

        return messages