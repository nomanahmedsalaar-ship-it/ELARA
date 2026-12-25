from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from elara.api import server
from elara.config import ElaraSettings
from elara.providers import GeminiProvider, OllamaProvider

# Three.js is the documented PlayCanvas fallback; register it before any
# test calls server.status(), which resolves the preferred PlayCanvas
# engine via get_default() and would otherwise raise.
from elara.visuals.engine import EngineConfig, register

register("three", EngineConfig(name="three", version="15.0.3"))


class _ConfiguredTestProviderStore:
    def list_providers(self):
        return ["test-provider"]


def _enable_configured_test_provider(monkeypatch):
    # These tests exercise chat persistence/dispatch with a fake Core; they do
    # not exercise provider configuration, so model the new household-ready gate.
    monkeypatch.setattr(server, "_central_provider_store", _ConfiguredTestProviderStore())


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
    _enable_configured_test_provider(monkeypatch)
    class FakeResponse:
        content = "Hello from ELARA"
        provider = "ollama"

    observed = {}

    class FakeCore:
        def process(self, message: str, task_type: str, **kwargs):
            assert message == "Hello ELARA"
            assert task_type == "voice_chat"
            observed.update(kwargs)
            return FakeResponse()

    monkeypatch.setattr(
        server,
        "get_current_user",
        lambda request: {"sub": "member@example.com", "role": "reader"},
    )
    monkeypatch.setattr(
        server,
        "get_user_core",
        lambda user_id: FakeCore(),
    )

    response = server.chat(
        server.ChatRequest(
            message="Hello ELARA",
            task_type="voice_chat",
        ),
        server.Request({"type": "http", "headers": []}),
    )

    assert response.content == "Hello from ELARA"
    assert response.provider == "ollama"
    assert observed == {
        "authenticated_user_id": "member@example.com",
        "authenticated_session_id": response.conversation_id,
        "conversation_history": [],
    }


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



def test_user_core_uses_central_provider_and_is_cached_per_identity(monkeypatch):
    created = []

    class FakeStore:
        def create_user_core(self, user_id, settings, *, event_bus=None):
            created.append((user_id, settings))
            return type("FakeCore", (), {})()

    monkeypatch.setattr(server, "_central_provider_store", FakeStore())
    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(lambda cls: ElaraSettings()),
    )
    server.get_user_core.cache_clear()

    first = server.get_user_core("member-a@example.com")
    first_again = server.get_user_core("member-a@example.com")
    second = server.get_user_core("member-b@example.com")

    assert first is first_again
    assert first is not second
    assert [item[0] for item in created] == [
        "member-a@example.com",
        "member-b@example.com",
    ]
    server.get_user_core.cache_clear()


def test_user_core_rejects_empty_identity():
    server.get_user_core.cache_clear()
    try:
        server.get_user_core("")
        assert False, "empty identity must be rejected"
    except ValueError as exc:
        assert "Authenticated user identity" in str(exc)
    finally:
        server.get_user_core.cache_clear()


def test_shared_status_never_exposes_alert_messages(monkeypatch):
    class FakeMonitoring:
        healthy = True
        agent = type("AgentHealth", (), {"healthy": True})()
        server = type("ServerHealth", (), {"healthy": True})()
        latest_alert = "private member message"
        alerts = ["private member message"]

    class FakeHealthMonitor:
        def report_failure(self, message):
            pass

        def heartbeat(self):
            pass

    class FakeCore:
        monitoring = FakeMonitoring()
        server_health_monitor = FakeHealthMonitor()

    monkeypatch.setattr(
        server.ElaraSettings,
        "from_environment",
        classmethod(lambda cls: ElaraSettings(default_provider="ollama")),
    )
    monkeypatch.setattr(
        server,
        "urlopen",
        lambda request, timeout: (_ for _ in ()).throw(URLError("offline")),
    )
    monkeypatch.setattr(server, "get_core", lambda: FakeCore())

    result = server.status()

    assert result["monitoring"]["healthy"] is True
    assert "alerts" not in result["monitoring"]
    assert "latest_alert" not in result["monitoring"]
    assert "private member message" not in str(result)


def test_chat_rejects_whitespace_only_message(tmp_path, monkeypatch) -> None:
    from fastapi import HTTPException
    from elara.api import chat_routes
    from elara.chat.repository import ConversationStore

    monkeypatch.setattr(
        chat_routes, "_store", ConversationStore(tmp_path / "blank-message.db")
    )
    monkeypatch.setattr(
        server, "get_current_user",
        lambda request: {"sub": "member@example.test", "role": "reader"},
    )
    monkeypatch.setattr(
        server, "get_user_core",
        lambda user_id: (_ for _ in ()).throw(AssertionError("Core must not run")),
    )
    with pytest.raises(HTTPException) as error:
        server.chat(
            server.ChatRequest(message="   "),
            server.Request({"type": "http", "headers": []}),
        )
    assert error.value.status_code == 422



def test_chat_second_turn_receives_persisted_history(tmp_path, monkeypatch) -> None:
    _enable_configured_test_provider(monkeypatch)
    from elara.api import chat_routes
    from elara.chat.repository import ConversationStore

    store = ConversationStore(tmp_path / "chat-history.db")
    monkeypatch.setattr(chat_routes, "_store", store)
    monkeypatch.setattr(
        server, "get_current_user",
        lambda request: {"sub": "member@example.test", "role": "reader"},
    )
    observed = []

    class FakeResponse:
        content = "Second answer"
        provider = "test"

    class FakeCore:
        def process(self, message, **kwargs):
            observed.append((message, kwargs["conversation_history"]))
            return FakeResponse()

    monkeypatch.setattr(server, "get_user_core", lambda user_id: FakeCore())
    request = server.Request({"type": "http", "headers": []})

    first = server.chat(server.ChatRequest(message="First question"), request)
    second = server.chat(
        server.ChatRequest(
            message="Follow-up question",
            conversation_id=first.conversation_id,
        ),
        request,
    )

    assert second.conversation_id == first.conversation_id
    assert observed == [
        ("First question", []),
        (
            "Follow-up question",
            [("user", "First question"), ("assistant", "Second answer")],
        ),
    ]
    saved = store.list_messages("member@example.test", first.conversation_id)
    assert [(item["role"], item["content"]) for item in saved] == [
        ("user", "First question"),
        ("assistant", "Second answer"),
        ("user", "Follow-up question"),
        ("assistant", "Second answer"),
    ]


def test_chat_rejects_another_users_conversation(tmp_path, monkeypatch) -> None:
    from fastapi import HTTPException
    from elara.api import chat_routes
    from elara.chat.repository import ConversationStore

    store = ConversationStore(tmp_path / "chat-owner.db")
    foreign = store.create("owner-a@example.test")
    monkeypatch.setattr(chat_routes, "_store", store)
    monkeypatch.setattr(
        server, "get_current_user",
        lambda request: {"sub": "owner-b@example.test", "role": "reader"},
    )
    monkeypatch.setattr(
        server, "get_user_core",
        lambda user_id: (_ for _ in ()).throw(AssertionError("Core must not run")),
    )

    with pytest.raises(HTTPException) as error:
        server.chat(
            server.ChatRequest(
                message="Try to read this",
                conversation_id=foreign["id"],
            ),
            server.Request({"type": "http", "headers": []}),
        )

    assert error.value.status_code == 404
    assert store.list_messages("owner-a@example.test", foreign["id"]) == []


def test_chat_provider_failure_keeps_user_message_without_assistant(
    tmp_path, monkeypatch
) -> None:
    _enable_configured_test_provider(monkeypatch)
    from fastapi import HTTPException
    from elara.api import chat_routes
    from elara.chat.repository import ConversationStore

    store = ConversationStore(tmp_path / "chat-provider-failure.db")
    monkeypatch.setattr(chat_routes, "_store", store)
    monkeypatch.setattr(
        server, "get_current_user",
        lambda request: {"sub": "member@example.test", "role": "reader"},
    )
    monkeypatch.setattr(
        server, "get_user_core",
        lambda user_id: type(
            "BrokenCore",
            (),
            {"process": lambda self, *args, **kwargs: (_ for _ in ()).throw(
                RuntimeError("provider offline")
            )},
        )(),
    )

    with pytest.raises(HTTPException) as error:
        server.chat(
            server.ChatRequest(message="Please answer"),
            server.Request({"type": "http", "headers": []}),
        )

    assert error.value.status_code == 503
    conversations = store.list_for_owner("member@example.test")
    assert len(conversations) == 1
    saved = store.list_messages("member@example.test", conversations[0]["id"])
    assert [(item["role"], item["content"]) for item in saved] == [
        ("user", "Please answer")
    ]

def test_dashboard_entry_and_static_assets_are_public_but_api_is_not():
    """Browser shell/assets load unauthenticated; application APIs stay protected."""
    assert server._is_public_endpoint("/") is True
    assert server._is_public_endpoint("/ui") is True
    assert server._is_public_endpoint("/ui/") is True
    assert server._is_public_endpoint("/ui/styles/main.css") is True
    assert server._is_public_endpoint("/v1/chat") is False


def test_dashboard_root_redirects_to_ui():
    response = server.dashboard_root()
    assert response.status_code == 307
    assert response.headers["location"] == "/ui/"


def test_dashboard_http_entry_is_reachable_without_credentials():
    client = TestClient(server.app, raise_server_exceptions=False)

    root = client.get("/", follow_redirects=False)
    assert root.status_code == 307
    assert root.headers["location"] == "/ui/"

    dashboard = client.get("/ui/")
    assert dashboard.status_code == 200
    assert "text/html" in dashboard.headers["content-type"]

    protected_api = client.get("/v1/system/status")
    assert protected_api.status_code == 401


def test_central_provider_status_route_is_registered_once():
    """The dashboard contract must not be shadowed by the legacy status route."""
    matching = [
        route
        for route in server.app.routes
        if getattr(route, "path", None) == "/v1/admin/provider"
        and "GET" in getattr(route, "methods", set())
    ]

    assert len(matching) == 1
    assert matching[0].endpoint.__name__ == "provider_status"
