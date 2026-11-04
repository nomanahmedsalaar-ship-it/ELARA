from elara.config import ElaraSettings
from elara.providers import (
    GeminiProvider,
    OllamaProvider,
    create_provider_router,
)


def test_factory_registers_ollama() -> None:
    settings = ElaraSettings(
        default_provider="ollama",
    )

    router = create_provider_router(settings)

    assert router.providers() == ["ollama"]
    assert router.default_provider == "ollama"
    assert isinstance(router.get("ollama"), OllamaProvider)


def test_factory_registers_gemini_when_key_exists() -> None:
    settings = ElaraSettings(
        default_provider="gemini",
        gemini_api_key="test-key",
        gemini_model="gemini-test-model",
    )

    router = create_provider_router(settings)

    assert router.providers() == ["gemini", "ollama"]
    assert router.default_provider == "gemini"
    assert isinstance(router.get("gemini"), GeminiProvider)


def test_factory_skips_gemini_without_key() -> None:
    settings = ElaraSettings(
        default_provider="ollama",
        gemini_api_key="",
    )

    router = create_provider_router(settings)

    assert router.providers() == ["ollama"]

    try:
        router.get("gemini")
        assert False
    except ValueError as exc:
        assert str(exc) == "Unknown AI provider: gemini"


def test_factory_uses_configured_default_provider() -> None:
    settings = ElaraSettings(
        default_provider="gemini",
        gemini_api_key="test-key",
    )

    router = create_provider_router(settings)

    assert router.default_provider == "gemini"


def test_factory_rejects_unavailable_default_provider() -> None:
    settings = ElaraSettings(
        default_provider="gemini",
        gemini_api_key="",
    )

    try:
        create_provider_router(settings)
        assert False
    except ValueError as exc:
        assert str(exc) == "Unknown default AI provider: gemini"
