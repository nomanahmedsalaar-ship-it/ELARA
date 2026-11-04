from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.providers.router import AIProviderRouter


class FakeProvider(BrainProvider):
    def __init__(self, name: str) -> None:
        self.name = name

    def generate(self, request: BrainRequest) -> BrainResponse:
        return BrainResponse(
            content=f"{self.name}: {request.message}",
            provider=self.name,
        )


class FailingProvider(BrainProvider):
    def generate(self, request: BrainRequest) -> BrainResponse:
        raise RuntimeError("provider unavailable")


def test_router_registers_and_gets_provider() -> None:
    ollama = FakeProvider("ollama")
    router = AIProviderRouter()

    router.register("Ollama", ollama)

    assert router.get("ollama") is ollama
    assert router.providers() == ["ollama"]


def test_router_generates_with_default_provider() -> None:
    ollama = FakeProvider("ollama")
    router = AIProviderRouter(
        providers={"ollama": ollama},
        default_provider="ollama",
    )

    response = router.generate(
        BrainRequest(message="Hello ELARA")
    )

    assert response.content == "ollama: Hello ELARA"
    assert response.provider == "ollama"


def test_router_can_select_specific_provider() -> None:
    ollama = FakeProvider("ollama")
    gemini = FakeProvider("gemini")

    router = AIProviderRouter(
        providers={
            "ollama": ollama,
            "gemini": gemini,
        },
        default_provider="ollama",
    )

    response = router.generate(
        BrainRequest(message="Hello ELARA"),
        provider="gemini",
    )

    assert response.content == "gemini: Hello ELARA"
    assert response.provider == "gemini"


def test_router_selects_provider_for_task_type() -> None:
    ollama = FakeProvider("ollama")
    gemini = FakeProvider("gemini")

    router = AIProviderRouter(
        providers={"ollama": ollama, "gemini": gemini},
        default_provider="ollama",
        task_providers={"voice_chat": "gemini"},
    )

    response = router.generate(
        BrainRequest(message="Hello ELARA", task_type="voice_chat")
    )

    assert response.provider == "gemini"


def test_router_voice_chat_falls_back_to_ollama() -> None:
    router = AIProviderRouter(
        providers={
            "gemini": FailingProvider(),
            "ollama": FakeProvider("ollama"),
        },
        default_provider="ollama",
        task_providers={"voice_chat": "gemini"},
        fallback_providers={"voice_chat": "ollama"},
    )

    response = router.generate(
        BrainRequest(message="Hello", task_type="voice_chat")
    )

    assert response.provider == "ollama"


def test_router_does_not_fallback_for_explicit_provider() -> None:
    router = AIProviderRouter(
        providers={
            "gemini": FailingProvider(),
            "ollama": FakeProvider("ollama"),
        },
        default_provider="ollama",
        fallback_providers={"voice_chat": "ollama"},
    )

    try:
        router.generate(
            BrainRequest(message="Hello", task_type="voice_chat"),
            provider="gemini",
        )
        assert False
    except RuntimeError as exc:
        assert str(exc) == "provider unavailable"


def test_router_set_default() -> None:
    ollama = FakeProvider("ollama")
    gemini = FakeProvider("gemini")

    router = AIProviderRouter(
        providers={
            "ollama": ollama,
            "gemini": gemini,
        },
        default_provider="ollama",
    )

    router.set_default("gemini")

    assert router.default_provider == "gemini"


def test_router_rejects_unknown_provider() -> None:
    router = AIProviderRouter()

    try:
        router.get("unknown")
        assert False
    except ValueError as exc:
        assert str(exc) == "Unknown AI provider: unknown"
