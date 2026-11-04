from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.core import ElaraCore
from elara.providers import AIProviderRouter
from elara.config import ElaraSettings


class RecordingGemini(BrainProvider):
    def __init__(self):
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        if len(self.requests) == 1:
            return BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"6 * 7"}}'
                ),
                provider="gemini",
            )

        return BrainResponse(
            content='{"action":"response","message":"42"}',
            provider="gemini",
        )


def test_core_gemini_router_preserves_provider_across_tool_loop(tmp_path):
    gemini = RecordingGemini()

    router = AIProviderRouter(
        providers={"gemini": gemini},
        default_provider="gemini",
    )

    core = ElaraCore(
        settings=ElaraSettings(default_provider="gemini"),
        provider_router=router,
        memory_path=tmp_path / "memory.json",
    )

    response = core.process("Calculate 6 * 7")

    assert response.provider == "gemini"
    assert response.content == "42"
    assert len(gemini.requests) == 2
    assert "Tool result:" in gemini.requests[1].message
    assert "42" in gemini.requests[1].message
    assert gemini.requests[1].task_type == "normal_chat"
