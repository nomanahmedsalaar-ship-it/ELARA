from elara.core import ElaraCore
from elara.memory import Memory


def test_core_uses_persistent_memory(tmp_path):
    memory_path = tmp_path / "memories.json"

    first = ElaraCore(memory_path=memory_path)

    first.memory.save(
        Memory(content="Noman is building ELARA.")
    )

    second = ElaraCore(memory_path=memory_path)

    results = second.memory_retriever.search("What is Noman building?")

    assert len(results) == 1
    assert results[0].content == "Noman is building ELARA."
