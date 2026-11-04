from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.execution import ExecutionFeedback, ExecutionStatus
from elara.providers.gemini import GeminiProvider


class FakeModels:
    def generate_content(self, model, contents):
        assert model == "gemini-test-model"
        assert "Reply in concise Roman Urdu using Latin script." in contents
        assert contents.endswith("User:\nHello ELARA")

        class Response:
            text = "Hello from Gemini"

        return Response()


class FakeClient:
    def __init__(self):
        self.models = FakeModels()


def test_gemini_provider_generates_response() -> None:
    settings = ElaraSettings(
        gemini_api_key="test-key",
        gemini_model="gemini-test-model",
    )

    provider = GeminiProvider(
        settings=settings,
        client=FakeClient(),
    )

    response = provider.generate(
        BrainRequest(message="Hello ELARA")
    )

    assert response.content == "Hello from Gemini"
    assert response.provider == "gemini"


def test_gemini_provider_requires_api_key() -> None:
    settings = ElaraSettings(
        gemini_api_key="",
        gemini_model="gemini-test-model",
    )

    try:
        GeminiProvider(settings=settings)
        assert False
    except ValueError as exc:
        assert str(exc) == "Gemini API key is required"


def test_gemini_prompt_includes_execution_feedback() -> None:
    request = BrainRequest(
        message="Continue",
        execution_feedback=ExecutionFeedback(
            success=True,
            status=ExecutionStatus.COMPLETED,
            completed_steps=("calculate",),
        ),
    )

    prompt = GeminiProvider._build_prompt(request)

    assert "EXECUTION FEEDBACK:" in prompt
    assert "Status: completed" in prompt
    assert "Completed steps: calculate" in prompt
