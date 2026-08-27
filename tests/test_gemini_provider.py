from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.providers.gemini import GeminiProvider


class FakeModels:
    def generate_content(self, model, contents):
        assert model == "gemini-test-model"
        assert contents == "User:\nHello ELARA"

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
