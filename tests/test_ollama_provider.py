from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.execution import ExecutionFeedback, ExecutionStatus
from elara.providers.ollama import OllamaProvider


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def read(self) -> bytes:
        return self.payload


def test_ollama_provider_generates_response(monkeypatch) -> None:
    payload = b'{"response":"Hello from Ollama","done":true}'

    captured = {}

    def fake_urlopen(request, timeout):
        captured["timeout"] = timeout
        return FakeResponse(payload)

    monkeypatch.setattr(
        "elara.providers.ollama.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        ollama_url="http://127.0.0.1:11434",
        ollama_timeout=180,
        default_model="test-model",
    )

    provider = OllamaProvider(settings)

    response = provider.generate(
        BrainRequest(
            message="Hello ELARA",
            memory_context="- Noman is building ELARA.",
        )
    )

    assert response.content == "Hello from Ollama"
    assert response.provider == "ollama"
    assert captured["timeout"] == 180


def test_ollama_prompt_includes_execution_feedback() -> None:
    request = BrainRequest(
        message="Continue",
        execution_feedback=ExecutionFeedback(
            success=False,
            status=ExecutionStatus.FAILED,
            current_step_id="calculate",
            error="bad input",
        ),
    )

    prompt = OllamaProvider._build_prompt(request)

    assert "EXECUTION FEEDBACK:" in prompt
    assert "Status: failed" in prompt
    assert "Current step: calculate" in prompt
    assert "Error: bad input" in prompt
