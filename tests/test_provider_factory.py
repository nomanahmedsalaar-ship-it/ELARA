import pytest

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.config import ElaraSettings
from elara.providers import GeminiProvider, OllamaProvider, create_provider_router
from elara.providers import factory


def test_factory_requires_an_explicit_primary_provider() -> None:
    with pytest.raises(ValueError, match="No primary AI provider is configured"):
        create_provider_router(ElaraSettings())


def test_factory_registers_selected_gemini_primary() -> None:
    settings = ElaraSettings(
        primary_provider="gemini",
        gemini_api_key="test-key",
        gemini_model="gemini-test-model",
    )
    router = create_provider_router(settings)
    assert router.providers() == ["gemini"]
    assert router.default_provider == "gemini"
    assert isinstance(router.get("gemini"), GeminiProvider)


def test_factory_never_allows_ollama_as_primary() -> None:
    settings = ElaraSettings(
        primary_provider="ollama",
        default_model="local-test-model",
    )
    with pytest.raises(ValueError, match="Ollama is a backup provider"):
        create_provider_router(settings)


def test_factory_registers_ollama_only_as_explicit_fallback() -> None:
    settings = ElaraSettings(
        primary_provider="gemini",
        fallback_provider="ollama",
        gemini_api_key="test-key",
        default_model="local-test-model",
    )
    router = create_provider_router(settings)
    assert router.default_provider == "gemini"
    assert router.providers() == ["gemini", "ollama"]
    assert isinstance(router.get("ollama"), OllamaProvider)


def test_factory_rejects_ollama_fallback_without_model() -> None:
    settings = ElaraSettings(
        primary_provider="gemini",
        fallback_provider="ollama",
        gemini_api_key="test-key",
    )
    with pytest.raises(ValueError, match="requires an explicitly configured local model"):
        create_provider_router(settings)


def test_factory_rejects_unavailable_primary_provider() -> None:
    settings = ElaraSettings(primary_provider="gemini", gemini_api_key="")
    with pytest.raises(ValueError, match="primary AI provider is unavailable"):
        create_provider_router(settings)


class FakeProvider(BrainProvider):
    def __init__(self, name: str, fail: bool = False) -> None:
        self.name = name
        self.fail = fail

    def generate(self, request: BrainRequest) -> BrainResponse:
        if self.fail:
            raise RuntimeError(f"{self.name} unavailable")
        return BrainResponse(content=self.name, provider=self.name)


def test_factory_falls_back_from_primary_to_configured_ollama(monkeypatch) -> None:
    monkeypatch.setattr(
        factory, "OllamaProvider", lambda settings: FakeProvider("ollama")
    )
    monkeypatch.setattr(
        factory,
        "GeminiProvider",
        lambda settings: FakeProvider("gemini", fail=True),
    )
    router = factory.create_provider_router(
        ElaraSettings(
            primary_provider="gemini",
            fallback_provider="ollama",
            gemini_api_key="test-key",
            default_model="local-test-model",
        )
    )

    response = router.generate(BrainRequest(message="Salam"))
    assert response.provider == "ollama"
    assert response.content == "ollama"


def test_factory_does_not_silently_choose_freellm_or_ollama() -> None:
    settings = ElaraSettings(
        freellm_base_url="https://example.invalid/v1",
        freellm_model="example-model",
        default_model="local-test-model",
    )
    with pytest.raises(ValueError, match="No primary AI provider is configured"):
        create_provider_router(settings)
