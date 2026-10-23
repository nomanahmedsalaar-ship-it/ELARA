import json
from unittest.mock import MagicMock, patch

from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.providers.freellm import FreeLLMAPIProvider


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def read(self) -> bytes:
        return self.payload


def _mock_urlopen(payload: bytes, timeout_s: int = 180):
    def wrapper(request, timeout):
        return FakeResponse(payload)
    return wrapper


def test_freellm_provider_generates_response(monkeypatch) -> None:
    raw = json.dumps({
        "choices": [{"message": {"content": "Hello from FreeLLMAPI"}}],
    }).encode()

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        _mock_urlopen(raw),
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="llama-3.1-8b",
        freellm_timeout=60,
    )
    provider = FreeLLMAPIProvider(settings)

    response = provider.generate(
        BrainRequest(
            message="Say hello",
            memory_context="- test memory",
        )
    )

    assert response.content == "Hello from FreeLLMAPI"
    assert response.provider == "freellm"


def test_freellm_prompt_uses_messages_format(monkeypatch) -> None:
    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    captured_payload = {}

    def fake_urlopen(request, timeout):
        captured_payload["data"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse(raw)

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="llama-3.1-8b",
    )
    provider = FreeLLMAPIProvider(settings)

    request = BrainRequest(
        message="test message",
        identity_context="I am ELARA",
        personality_context="Helpful AI",
        state_context="running",
        memory_context="- fact 1",
        tool_context="tool_1: does something",
    )
    provider.generate(request)

    payload = captured_payload["data"]
    messages = payload["messages"]

    # Verify messages array structure
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"

    # Verify system message contains identity, personality, state, memory, tools
    sys_content = messages[0]["content"]
    assert "ELARA IDENTITY:" in sys_content
    assert "I am ELARA" in sys_content
    assert "ELARA PERSONALITY:" in sys_content
    assert "Helpful AI" in sys_content
    assert "ELARA STATE:" in sys_content
    assert "running" in sys_content
    assert "Relevant memory:" in sys_content
    assert "fact 1" in sys_content
    assert "Available tools:" in sys_content
    assert "tool_1" in sys_content

    # Verify user message
    assert messages[1]["content"] == "test message"


def test_freellm_prompt_includes_execution_feedback(monkeypatch) -> None:
    from elara.execution import ExecutionFeedback, ExecutionStatus

    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        _mock_urlopen(raw),
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="test",
    )
    provider = FreeLLMAPIProvider(settings)

    request = BrainRequest(
        message="Continue",
        execution_feedback=ExecutionFeedback(
            success=False,
            status=ExecutionStatus.FAILED,
            current_step_id="calculate",
            error="bad input",
        ),
    )

    messages = FreeLLMAPIProvider._build_messages(request)
    sys_content = messages[0]["content"]

    assert "EXECUTION FEEDBACK:" in sys_content
    assert "Status: failed" in sys_content
    assert "Current step: calculate" in sys_content
    assert "Error: bad input" in sys_content


def test_freellm_prompt_includes_response_language_rule(monkeypatch) -> None:
    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        _mock_urlopen(raw),
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="test",
    )
    provider = FreeLLMAPIProvider(settings)

    request = BrainRequest(
        message="Hello",
    )

    messages = FreeLLMAPIProvider._build_messages(request)
    sys_content = messages[0]["content"]

    assert "Response language rule:" in sys_content
    assert "Roman Urdu" in sys_content


def test_freellm_execution_planning_requests_json_format(monkeypatch) -> None:
    raw = json.dumps({
        "choices": [{"message": {"content": '{"action":"response","message":"done"}'}}],
    }).encode()

    captured_payload = {}

    def fake_urlopen(request, timeout):
        captured_payload["data"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse(raw)

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="test",
    )
    provider = FreeLLMAPIProvider(settings)

    request = BrainRequest(
        message="Plan execution",
        task_type="execution_planning",
    )
    provider.generate(request)

    payload = captured_payload["data"]
    assert payload["response_format"] == {"type": "json_object"}


def test_freellm_normal_chat_no_response_format(monkeypatch) -> None:
    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    captured_payload = {}

    def fake_urlopen(request, timeout):
        captured_payload["data"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse(raw)

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="test",
    )
    provider = FreeLLMAPIProvider(settings)

    request = BrainRequest(
        message="Just chat",
        task_type="normal_chat",
    )
    provider.generate(request)

    payload = captured_payload["data"]
    assert "response_format" not in payload


def test_freellm_base_url_no_double_v1(monkeypatch) -> None:
    """Verify the base URL is not doubled with /v1/chat/completions."""
    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    captured_url = {}

    def fake_urlopen(request, timeout):
        captured_url["url"] = request.full_url
        return FakeResponse(raw)

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="test",
    )
    provider = FreeLLMAPIProvider(settings)

    provider.generate(BrainRequest(message="test"))

    assert captured_url["url"] == "http://127.0.0.1:31415/v1/chat/completions"
    # Should NOT be /v1/v1/
    assert "/v1/v1/" not in captured_url["url"]


def test_freellm_base_url_without_v1_suffix(monkeypatch) -> None:
    """When base URL doesn't have /v1, endpoint still works."""
    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    captured_url = {}

    def fake_urlopen(request, timeout):
        captured_url["url"] = request.full_url
        return FakeResponse(raw)

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415",
        freellm_model="test",
    )
    provider = FreeLLMAPIProvider(settings)

    provider.generate(BrainRequest(message="test"))

    assert captured_url["url"] == "http://127.0.0.1:31415/chat/completions"


def test_freellm_sends_bearer_auth_when_key_set(monkeypatch) -> None:
    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    captured_headers = {}

    def fake_urlopen(request, timeout):
        captured_headers["data"] = dict(request.headers)
        return FakeResponse(raw)

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="test",
        freellm_api_key="secret-key-never-printed",
    )
    provider = FreeLLMAPIProvider(settings)

    provider.generate(BrainRequest(message="test"))

    assert "Authorization" in captured_headers["data"]
    assert captured_headers["data"]["Authorization"] == "Bearer secret-key-never-printed"


def test_freellm_no_auth_when_key_empty(monkeypatch) -> None:
    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    captured_headers = {}

    def fake_urlopen(request, timeout):
        captured_headers["data"] = dict(request.headers)
        return FakeResponse(raw)

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="test",
        freellm_api_key="",
    )
    provider = FreeLLMAPIProvider(settings)

    provider.generate(BrainRequest(message="test"))

    assert "Authorization" not in captured_headers["data"]


def test_freellm_missing_base_url_raises() -> None:
    settings = ElaraSettings(
        freellm_base_url="",
        freellm_model="test",
    )
    provider = FreeLLMAPIProvider(settings)

    try:
        provider.generate(BrainRequest(message="test"))
        assert False, "Should have raised ValueError"
    except ValueError as exc:
        assert "base URL not configured" in str(exc)


def test_freellm_missing_model_raises() -> None:
    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="",
    )
    provider = FreeLLMAPIProvider(settings)

    try:
        provider.generate(BrainRequest(message="test"))
        assert False, "Should have raised ValueError"
    except ValueError as exc:
        assert "model not configured" in str(exc)


def test_freellm_uses_custom_timeout(monkeypatch) -> None:
    raw = json.dumps({
        "choices": [{"message": {"content": "ok"}}],
    }).encode()

    captured_timeout = {}

    def fake_urlopen(request, timeout):
        captured_timeout["value"] = timeout
        return FakeResponse(raw)

    monkeypatch.setattr(
        "elara.providers.freellm.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        freellm_base_url="http://127.0.0.1:31415/v1",
        freellm_model="test",
        freellm_timeout=300,
    )
    provider = FreeLLMAPIProvider(settings)

    provider.generate(BrainRequest(message="test"))

    assert captured_timeout["value"] == 300
