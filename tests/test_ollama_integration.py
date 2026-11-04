import pytest
from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.providers import OllamaProvider


def _ollama_available() -> bool:
    """Check if Ollama is configured and available for integration tests."""
    settings = ElaraSettings.from_environment()
    return bool(settings.ollama_url and settings.default_model)


@pytest.mark.skipif(not _ollama_available(), reason="Ollama not configured/available for integration test")
def test_ollama_provider_generates_real_response() -> None:
    settings = ElaraSettings.from_environment()
    provider = OllamaProvider(settings)

    response = provider.generate(
        BrainRequest(message="Reply with exactly: ELARA ONLINE")
    )

    assert response.provider == "ollama"
    assert "ELARA ONLINE" in response.content
