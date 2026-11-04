from elara.core import ElaraCore


def test_core_can_remember_user_fact(tmp_path):
    memory_path = tmp_path / "memories.json"

    elara = ElaraCore(memory_path=memory_path)

    elara.remember(
        "Noman's name is Noman.",
        memory_type="semantic",
    )

    memories = elara.memory.all()

    assert len(memories) == 1
    assert memories[0].content == "Noman's name is Noman."
    assert memories[0].memory_type == "semantic"
