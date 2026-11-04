from elara.brain import BrainProvider, BrainResponse
from elara.config import ElaraSettings
from elara.core import ElaraCore
from elara.providers import AIProviderRouter


class FakeGeminiProvider(BrainProvider):
    def generate(self, request):
        return BrainResponse(
            content='{"action":"response","message":"Gemini path works"}',
            provider="gemini",
        )


def test_core_routes_process_through_gemini(tmp_path):
    settings = ElaraSettings(
        default_provider="gemini",
    )

    router = AIProviderRouter(
        providers={
            "gemini": FakeGeminiProvider(),
        },
        default_provider="gemini",
    )

    core = ElaraCore(
        settings=settings,
        provider_router=router,
        memory_path=tmp_path / "memory.json",
    )

    response = core.process("Hello Gemini")

    assert response.content == "Gemini path works"
    assert response.provider == "gemini"
