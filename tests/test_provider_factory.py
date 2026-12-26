import pytest

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.config import ElaraSettings
from elara.providers import GeminiProvider, OllamaProvider, create_provider_router
from elara.providers import factory


def test_factory_defaults_to_installer_provisioned_ollama_primary() -> None:
    router = create_provider_router(ElaraSettings())
    assert router.default_provider == "ollama"
    assert router.providers() == ["ollama"]
    assert isinstance(router.get("ollama"), OllamaProvider)


def test_factory_can_use_explicit_cloud_primary_without_losing_local_brain() -> None:
    settings = ElaraSettings(
        primary_provider="gemini",
        gemini_api_key="test-key",
        gemini_model="gemini-test-model",
    )
    router = create_provider_router(settings)
    assert router.default_provider == "gemini"
    assert router.providers() == ["gemini", "ollama"]
    assert isinstance(router.get("gemini"), GeminiProvider)


def test_factory_rejects_missing_local_model_for_ollama_primary() -> None:
    with pytest.raises(ValueError, match="local brain is not configured"):
        create_provider_router(ElaraSettings(default_model="", primary_provider="ollama"))


def test_factory_registers_only_explicit_cloud_fallback() -> None:
    settings = ElaraSettings(
        primary_provider="ollama",
        fallback_provider="gemini",
        gemini_api_key="test-key",
        default_model="local-test-model",
    )
    router = create_provider_router(settings)
    assert router.default_provider == "ollama"
    assert router.providers() == ["gemini", "ollama"]


def test_factory_rejects_unavailable_fallback() -> None:
    with pytest.raises(ValueError, match="fallback AI provider is unavailable"):
        create_provider_router(ElaraSettings(fallback_provider="gemini"))


def test_factory_rejects_same_primary_and_fallback() -> None:
    with pytest.raises(ValueError, match="must be different"):
        create_provider_router(ElaraSettings(fallback_provider="ollama"))


class FakeProvider(BrainProvider):
    def __init__(self, name: str, fail: bool = False) -> None:
        self.name = name
        self.fail = fail

    def generate(self, request: BrainRequest) -> BrainResponse:
        if self.fail:
            raise RuntimeError(f"{self.name} unavailable")
        return BrainResponse(content=self.name, provider=self.name)


def test_factory_falls_back_from_ollama_to_explicit_gemini(monkeypatch) -> None:
    monkeypatch.setattr(factory, "OllamaProvider", lambda settings: FakeProvider("ollama", fail=True))
    monkeypatch.setattr(factory, "GeminiProvider", lambda settings: FakeProvider("gemini"))
    router = factory.create_provider_router(
        ElaraSettings(
            primary_provider="ollama",
            fallback_provider="gemini",
            gemini_api_key="test-key",
            default_model="local-test-model",
        )
    )

    response = router.generate(BrainRequest(message="Salam"))
    assert response.provider == "gemini"
    assert response.content == "gemini"


def test_factory_never_silently_selects_a_cloud_provider() -> None:
    settings = ElaraSettings(
        primary_provider="ollama",
        freellm_base_url="https://example.invalid/v1",
        freellm_model="example-model",
    )
    router = create_provider_router(settings)
    assert router.default_provider == "ollama"
