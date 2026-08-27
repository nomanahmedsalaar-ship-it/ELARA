from elara.api import server
from elara.config import ElaraSettings
from elara.providers import GeminiProvider, OllamaProvider


def test_health() -> None:
    response = server.health()

    assert response == {
        "status": "ok",
        "service": "elara",
    }


def test_chat_returns_response(monkeypatch) -> None:
    class FakeResponse:
        content = "Hello from ELARA"
        provider = "ollama"

    class FakeCore:
        def process(self, message: str):
            assert message == "Hello ELARA"
            return FakeResponse()

    monkeypatch.setattr(
        server,
        "get_core",
        lambda: FakeCore(),
    )

    response = server.chat(
        server.ChatRequest(message="Hello ELARA")
    )

    assert response.content == "Hello from ELARA"
    assert response.provider == "ollama"


def test_chat_request_rejects_empty_message() -> None:
    try:
        server.ChatRequest(message="")
        assert False
    except ValueError:
        assert True


def test_api_core_uses_configured_ollama_provider(monkeypatch) -> None:
    settings = ElaraSettings(
        default_provider="ollama",
    )

    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(lambda cls: settings),
    )

    server.get_core.cache_clear()

    core = server.get_core()

    assert core.provider_router.default_provider == "ollama"
    assert isinstance(core.provider_router.get("ollama"), OllamaProvider)

    server.get_core.cache_clear()


def test_api_core_uses_configured_gemini_provider(monkeypatch) -> None:
    settings = ElaraSettings(
        default_provider="gemini",
        gemini_api_key="test-key",
    )

    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(lambda cls: settings),
    )

    server.get_core.cache_clear()

    core = server.get_core()

    assert core.provider_router.default_provider == "gemini"
    assert isinstance(core.provider_router.get("gemini"), GeminiProvider)

    server.get_core.cache_clear()
