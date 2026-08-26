from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.core import ElaraCore
from elara.memory import Memory


class TestBrain(BrainProvider):
    def generate(self, request: BrainRequest) -> BrainResponse:
        return BrainResponse(
            content=request.memory_context or "NO MEMORY",
            provider="test",
        )


def test_core_processes_message_with_memory() -> None:
    elara = ElaraCore(brain=TestBrain())

    elara.memory.save(
        Memory(content="Noman is building ELARA.")
    )

    response = elara.process("What is Noman building?")

    assert response.provider == "test"
    assert "Noman is building ELARA." in response.content


def test_core_processes_message_without_matching_memory() -> None:
    elara = ElaraCore(brain=TestBrain())

    elara.memory.save(
        Memory(content="Noman is building ELARA.")
    )

    response = elara.process("What is the weather today?")

    assert response.provider == "test"
    assert response.content == "NO MEMORY"


def test_core_requires_brain_provider() -> None:
    elara = ElaraCore()

    try:
        elara.process("Hello ELARA")
    except RuntimeError as exc:
        assert str(exc) == "No brain provider configured"
    else:
        raise AssertionError("Expected RuntimeError")


def test_core_rejects_empty_message() -> None:
    elara = ElaraCore(brain=TestBrain())

    try:
        elara.process("   ")
    except ValueError as exc:
        assert str(exc) == "Message cannot be empty"
    else:
        raise AssertionError("Expected ValueError")
