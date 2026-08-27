from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.core import ElaraCore


class TestBrain(BrainProvider):
    def generate(self, request: BrainRequest) -> BrainResponse:
        return BrainResponse(
            content='{"action":"response","message":"Python"}',
            provider="test",
        )


def test_core_automatically_remembers_user_fact(tmp_path):
    memory_path = tmp_path / "memories.json"

    elara = ElaraCore(
        brain=TestBrain(),
        memory_path=memory_path,
    )

    response = elara.process(
        "Remember that my favorite programming language is Python."
    )

    assert response.content == "Python"

    memories = elara.memory.all()

    assert len(memories) == 1
    assert (
        memories[0].content
        == "my favorite programming language is Python."
    )
    assert memories[0].memory_type == "semantic"


def test_core_does_not_save_normal_question(tmp_path):
    memory_path = tmp_path / "memories.json"

    elara = ElaraCore(
        brain=TestBrain(),
        memory_path=memory_path,
    )

    elara.process(
        "What is my favorite programming language?"
    )

    assert elara.memory.all() == []
