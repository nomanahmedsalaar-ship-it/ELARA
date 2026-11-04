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

def test_core_returns_structured_profile_recall(tmp_path):
    elara = ElaraCore(
        brain=MemoryEchoBrain(),
        memory_path=tmp_path / "memory.json",
    )

    elara.process("My name is Noman.")
    elara.process("I am building ELARA.")
    elara.process("My favorite programming language is Python.")
    elara.process("My hobbies are gaming and technology.")

    response = elara.process(
        "What do you know about me?"
    )

    assert "Name: Noman" in response.content
    assert "Projects: I am building ELARA." in response.content
    assert "Preferences: My favorite programming language is Python." in response.content
    assert "Hobbies: My hobbies are gaming and technology." in response.content
