from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.core import ElaraCore


class RecallBrain(BrainProvider):
    def generate(self, request: BrainRequest) -> BrainResponse:
        return BrainResponse(
            content=request.memory_context or "NO MEMORY",
            provider="test",
        )


def test_core_profile_recall_includes_user_memories(tmp_path):
    elara = ElaraCore(
        brain=RecallBrain(),
        memory_path=tmp_path / "memories.json",
    )

    elara.process("My name is Noman.")
    elara.process("My favorite programming language is Python.")

    response = elara.process(
        "What do you remember about me?"
    )

    assert "- Name: Noman" in response.content
    assert (
        "- Preferences: My favorite programming language is Python."
        in response.content
    )


def test_core_normal_question_still_uses_relevant_retrieval(tmp_path):
    elara = ElaraCore(
        brain=RecallBrain(),
        memory_path=tmp_path / "memories.json",
    )

    elara.process("My name is Noman.")

    response = elara.process(
        "What is my name?"
    )

    assert "My name is Noman." in response.content
