import asyncio
import json

import pytest

from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.providers import freellm


class FakeStreamingResponse:
    def __init__(self, lines: list[bytes]) -> None:
        self.lines = iter(lines)
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def readline(self) -> bytes:
        return next(self.lines, b"")

    def close(self) -> None:
        self.closed = True


def _settings() -> ElaraSettings:
    return ElaraSettings(
        freelmm_base_url="https://example.test/v1",
    )


def _settings_with_supported_fields() -> ElaraSettings:
    # Build from the project's real settings factory to avoid depending on
    # unrelated required constructor fields.
    return ElaraSettings.from_environment()


@pytest.mark.asyncio
async def test_freellm_stream_yields_incremental_sse_content(monkeypatch) -> None:
    settings = _settings_with_supported_fields()
    object.__setattr__(settings, "freellm_base_url", "https://example.test/v1")
    object.__setattr__(settings, "freellm_model", "test-model")
    response = FakeStreamingResponse([
        b'data: {"choices":[{"delta":{"content":"Hello"}}]}\\n',
        b"\\n",
        b'data: {"choices":[{"delta":{"content":" world"}}]}\\n',
        b"\\n",
        b"data: [DONE]\\n",
    ])
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return response

    monkeypatch.setattr(freellm, "urlopen", fake_urlopen)
    provider = freellm.FreeLLMAPIProvider(settings)

    chunks = [
        chunk async for chunk in provider.generate_stream(BrainRequest(message="Hi"))
    ]

    assert chunks == ["Hello", " world"]
    assert captured["payload"]["stream"] is True
    assert response.closed


@pytest.mark.asyncio
async def test_freellm_stream_ignores_role_and_empty_deltas(monkeypatch) -> None:
    settings = _settings_with_supported_fields()
    object.__setattr__(settings, "freellm_base_url", "https://example.test/v1")
    object.__setattr__(settings, "freellm_model", "test-model")
    response = FakeStreamingResponse([
        b'data: {"choices":[{"delta":{"role":"assistant"}}]}\\n',
        b"data: {bad json}\\n",
        b'data: {"choices":[{"delta":{"content":"ok"}}]}\\n',
        b"data: [DONE]\\n",
    ])
    monkeypatch.setattr(freellm, "urlopen", lambda *_args, **_kwargs: response)
    provider = freellm.FreeLLMAPIProvider(settings)

    chunks = [
        chunk async for chunk in provider.generate_stream(BrainRequest(message="Hi"))
    ]

    assert chunks == ["ok"]


@pytest.mark.asyncio
async def test_freellm_stream_cancellation_closes_response(monkeypatch) -> None:
    settings = _settings_with_supported_fields()
    object.__setattr__(settings, "freellm_base_url", "https://example.test/v1")
    object.__setattr__(settings, "freellm_model", "test-model")
    response = FakeStreamingResponse([
        b'data: {"choices":[{"delta":{"content":"first"}}]}\\n',
        b'data: {"choices":[{"delta":{"content":"second"}}]}\\n',
    ])
    monkeypatch.setattr(freellm, "urlopen", lambda *_args, **_kwargs: response)
    provider = freellm.FreeLLMAPIProvider(settings)
    cancel_event = asyncio.Event()
    iterator = provider.generate_stream(
        BrainRequest(message="Hi"), cancel_event=cancel_event
    )

    assert await anext(iterator) == "first"
    cancel_event.set()
    with pytest.raises(asyncio.CancelledError):
        await anext(iterator)
    assert response.closed
