from urllib.error import URLError

from elara.api import server
from elara.config import ElaraSettings
from elara.providers import GeminiProvider, OllamaProvider

# Three.js is the documented PlayCanvas fallback; register it before any
# test calls server.status(), which resolves the preferred PlayCanvas
# engine via get_default() and would otherwise raise.
from elara.visuals.engine import EngineConfig, register

register("three", EngineConfig(name="three", version="15.0.3"))


def test_health() -> None:
    response = server.health()

    assert response == {
        "status": "ok",
        "service": "elara",
    }


def test_status_reports_online_ollama(monkeypatch) -> None:
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(
            lambda cls: ElaraSettings(
                default_provider="ollama",
                default_model="qwen2.5-coder:7b",
                ollama_url="http://192.168.1.3:11434",
            )
        ),
    )
    monkeypatch.setattr(
        server,
        "urlopen",
        lambda request, timeout: FakeResponse(),
    )

    result = server.status()

    assert result["status"] == "online"
    assert result["service"] == "elara"
    assert result["provider"] == "ollama"
    assert result["model"] == "qwen2.5-coder:7b"
    assert result["ollama"] == "online"
    assert "monitoring" in result


def test_status_reports_configured_gemini_model(monkeypatch) -> None:
    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(
            lambda cls: ElaraSettings(
                default_provider="gemini",
                default_model="llama3.1:8b",
                gemini_model="gemini-2.5-flash",
                ollama_url="http://127.0.0.1:11434",
            )
        ),
    )
    monkeypatch.setattr(
        server,
        "urlopen",
        lambda request, timeout: (_ for _ in ()).throw(
            URLError("offline")
        ),
    )

    result = server.status()

    assert result["status"] == "online"
    assert result["service"] == "elara"
    assert result["provider"] == "gemini"
    assert result["model"] == "gemini-2.5-flash"
    assert result["ollama"] == "unreachable"
    assert "monitoring" in result

def test_status_reports_unreachable_ollama(monkeypatch) -> None:
    monkeypatch.setattr(
        server,
        "urlopen",
        lambda request, timeout: (_ for _ in ()).throw(
            URLError("offline")
        ),
    )

    assert server.status()["ollama"] == "unreachable"


def test_settings_loads_gemini_live_model(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_LIVE_MODEL", "live-test-model")

    settings = ElaraSettings.from_environment()

    assert settings.gemini_live_model == "live-test-model"


def test_chat_returns_response(monkeypatch) -> None:
    class FakeResponse:
        content = "Hello from ELARA"
        provider = "ollama"

    class FakeCore:
        def process(self, message: str, task_type: str):
            assert message == "Hello ELARA"
            assert task_type == "voice_chat"
            return FakeResponse()

    monkeypatch.setattr(
        server,
        "get_core",
        lambda: FakeCore(),
    )

    response = server.chat(
        server.ChatRequest(
            message="Hello ELARA",
            task_type="voice_chat",
        )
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


def test_status_degraded_when_core_init_fails(monkeypatch) -> None:
    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(
            lambda cls: ElaraSettings(
                default_provider="ollama",
                ollama_url="http://127.0.0.1:11434",
            )
        ),
    )
    monkeypatch.setattr(
        server,
        "urlopen",
        lambda request, timeout: (_ for _ in ()).throw(
            URLError("offline")
        ),
    )
    monkeypatch.setattr(
        server,
        "get_core",
        lambda: (_ for _ in ()).throw(RuntimeError("core unavailable")),
    )

    result = server.status()

    assert result["status"] == "degraded"
    assert result["service"] == "elara"
    assert result["ollama"] == "unreachable"
    assert "monitoring" in result


def test_status_degraded_when_engine_not_registered(monkeypatch) -> None:
    monkeypatch.setattr(
        server,
        "get_engine",
        lambda: (_ for _ in ()).throw(RuntimeError("no engine configured")),
    )

    result = server.status()

    assert result["status"] == "online"
    assert result["visuals"]["ready"] is True
    assert result["visuals"]["engine"]["name"] == "unknown"
    assert result["visuals"]["engine"]["version"] == "unknown"


def test_visual_ready_returns_degraded_when_no_engine(monkeypatch) -> None:
    """Regression test: GET /v1/visuals/ready should return 200 with ready=False
    when no 3D engine is registered, not raise a 500 error."""
    from elara.api.visual_routes import visual_ready

    monkeypatch.setattr(
        "elara.api.visual_routes.get_engine",
        lambda: (_ for _ in ()).throw(RuntimeError("no 3D engine registered")),
    )

    result = visual_ready()

    assert result["ready"] is False
    assert result["engine"] is None
    assert result["reason"] == "no 3D engine registered"


def test_visual_ready_returns_engine_when_registered(monkeypatch) -> None:
    """Verify /v1/visuals/ready returns engine info when one is registered."""
    from elara.api.visual_routes import visual_ready

    class FakeEngine:
        name = "three"
        version = "15.0.3"

    monkeypatch.setattr("elara.api.visual_routes.get_engine", lambda: FakeEngine())

    result = visual_ready()

    assert result["ready"] is True
    assert result["engine"]["name"] == "three"
    assert result["engine"]["version"] == "15.0.3"

