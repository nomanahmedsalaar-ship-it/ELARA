from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.providers import OllamaProvider


def test_ollama_provider_generates_real_response() -> None:
    settings = ElaraSettings.from_environment()
    provider = OllamaProvider(settings)

    response = provider.generate(
        BrainRequest(message="Reply with exactly: ELARA ONLINE")
    )

    assert response.provider == "ollama"
    assert "ELARA ONLINE" in response.content
