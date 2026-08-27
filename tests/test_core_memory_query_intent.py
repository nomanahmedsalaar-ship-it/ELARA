from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.core import ElaraCore


class MemoryEchoBrain(BrainProvider):
    def generate(self, request: BrainRequest) -> BrainResponse:
        return BrainResponse(
            content=request.memory_context or "NO MEMORY",
            provider="test",
        )


def test_core_uses_name_intent_for_recall(tmp_path):
    elara = ElaraCore(
        brain=MemoryEchoBrain(),
        memory_path=tmp_path / "memory.json",
    )

    elara.process("My name is Noman.")

    response = elara.process(
        "What do you call me?"
    )

    assert response.content == "- My name is Noman."


def test_core_uses_project_intent_for_recall(tmp_path):
    elara = ElaraCore(
        brain=MemoryEchoBrain(),
        memory_path=tmp_path / "memory.json",
    )

    elara.process("I am building ELARA.")

    response = elara.process(
        "What am I building?"
    )

    assert response.content == "- I am building ELARA."
