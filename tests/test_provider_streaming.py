import asyncio

import pytest

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.providers.router import AIProviderRouter


class LegacyProvider(BrainProvider):
    def generate(self, request: BrainRequest) -> BrainResponse:
        return BrainResponse(content=f"complete:{request.message}", provider="legacy")


class StreamProvider(BrainProvider):
    def __init__(self, chunks: list[str], *, error: Exception | None = None) -> None:
        self.chunks = chunks
        self.error = error
        self.cancel_seen = False

    def generate(self, request: BrainRequest) -> BrainResponse:
        return BrainResponse(content="unused", provider="stream")

    async def generate_stream(self, request, cancel_event=None):
        for chunk in self.chunks:
            if cancel_event is not None and cancel_event.is_set():
                self.cancel_seen = True
                raise asyncio.CancelledError
            yield chunk
        if self.error is not None:
            raise self.error


@pytest.mark.asyncio
async def test_legacy_provider_has_compatible_single_chunk_stream() -> None:
    provider = LegacyProvider()

    chunks = [
        chunk async for chunk in provider.generate_stream(BrainRequest(message="hello"))
    ]

    assert chunks == ["complete:hello"]


@pytest.mark.asyncio
async def test_router_streams_using_task_provider() -> None:
    default = StreamProvider(["default"])
    preferred = StreamProvider(["one", "two"])
    router = AIProviderRouter(
        providers={"default": default, "preferred": preferred},
        default_provider="default",
        task_providers={"normal_chat": "preferred"},
    )

    chunks = [
        chunk async for chunk in router.generate_stream(
            BrainRequest(message="hello", task_type="normal_chat")
        )
    ]

    assert chunks == ["one", "two"]


@pytest.mark.asyncio
async def test_router_stream_falls_back_only_before_first_chunk() -> None:
    preferred = StreamProvider([], error=RuntimeError("provider unavailable"))
    fallback = StreamProvider(["fallback"])
    router = AIProviderRouter(
        providers={"preferred": preferred, "fallback": fallback},
        default_provider="fallback",
        task_providers={"normal_chat": "preferred"},
        fallback_providers={"normal_chat": "fallback"},
    )

    chunks = [
        chunk async for chunk in router.generate_stream(
            BrainRequest(message="hello", task_type="normal_chat")
        )
    ]

    assert chunks == ["fallback"]


@pytest.mark.asyncio
async def test_router_never_switches_provider_after_emitting_output() -> None:
    preferred = StreamProvider(["partial"], error=RuntimeError("connection lost"))
    fallback = StreamProvider(["must-not-appear"])
    router = AIProviderRouter(
        providers={"preferred": preferred, "fallback": fallback},
        default_provider="fallback",
        task_providers={"normal_chat": "preferred"},
        fallback_providers={"normal_chat": "fallback"},
    )

    iterator = router.generate_stream(
        BrainRequest(message="hello", task_type="normal_chat")
    )
    assert await anext(iterator) == "partial"
    with pytest.raises(RuntimeError, match="connection lost"):
        await anext(iterator)


@pytest.mark.asyncio
async def test_explicit_provider_stream_does_not_fallback() -> None:
    preferred = StreamProvider([], error=RuntimeError("provider unavailable"))
    fallback = StreamProvider(["must-not-appear"])
    router = AIProviderRouter(
        providers={"preferred": preferred, "fallback": fallback},
        default_provider="fallback",
        fallback_providers={"normal_chat": "fallback"},
    )

    with pytest.raises(RuntimeError, match="provider unavailable"):
        [
            chunk async for chunk in router.generate_stream(
                BrainRequest(message="hello", task_type="normal_chat"),
                provider="preferred",
            )
        ]


@pytest.mark.asyncio
async def test_stream_cancellation_is_forwarded_to_provider() -> None:
    provider = StreamProvider(["first", "second"])
    router = AIProviderRouter(
        providers={"stream": provider},
        default_provider="stream",
    )
    cancel_event = asyncio.Event()
    iterator = router.generate_stream(
        BrainRequest(message="hello"), cancel_event=cancel_event
    )

    assert await anext(iterator) == "first"
    cancel_event.set()
    with pytest.raises(asyncio.CancelledError):
        await anext(iterator)
    assert provider.cancel_seen
