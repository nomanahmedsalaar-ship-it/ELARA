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
from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.core import ElaraCore


class RecallBrain(BrainProvider):
    def generate(self, request: BrainRequest) -> BrainResponse:
        if "my favorite programming language is Python." in request.memory_context:
            return BrainResponse(
                content='{"action":"response","message":"Python"}',
                provider="test",
            )

        return BrainResponse(
            content='{"action":"response","message":"I don''t know"}',
            provider="test",
        )


def test_core_remembers_then_recalls_user_fact(tmp_path):
    memory_path = tmp_path / "memories.json"

    elara = ElaraCore(
        brain=RecallBrain(),
        memory_path=memory_path,
    )

    elara.process(
        "Remember that my favorite programming language is Python."
    )

    response = elara.process(
        "What is my favorite programming language?"
    )

    assert response.content == "Python"



def test_authenticated_core_requires_explicit_memory_consent_to_save(tmp_path):
    elara = ElaraCore(
        brain=TestBrain(),
        memory_path=tmp_path / "memories.json",
    )
    elara.require_memory_consent = True
    elara.memory_consent_checker = lambda: False

    response = elara.process(
        "Remember that my favorite programming language is Python.",
        authenticated_user_id="alice@example.test",
    )

    assert "memory is currently disabled" in response.content.lower()
    assert elara.memory.all() == []


def test_authenticated_core_saves_memory_after_explicit_consent(tmp_path):
    elara = ElaraCore(
        brain=TestBrain(),
        memory_path=tmp_path / "memories.json",
    )
    elara.require_memory_consent = True
    elara.memory_consent_checker = lambda: True

    elara.process(
        "Remember that my favorite programming language is Python.",
        authenticated_user_id="alice@example.test",
    )

    assert len(elara.memory.all()) == 1


def test_authenticated_core_does_not_recall_saved_memory_without_consent(tmp_path):
    elara = ElaraCore(
        brain=TestBrain(),
        memory_path=tmp_path / "memories.json",
    )
    elara.memory_writer.save("User's favorite programming language is Python.")
    elara.require_memory_consent = True
    elara.memory_consent_checker = lambda: False

    response = elara.process(
        "What do you remember about my favorite programming language?",
        authenticated_user_id="alice@example.test",
    )

    assert "memory is disabled" in response.content.lower()
