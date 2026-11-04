from elara.core import ElaraCore
from elara.memory import Memory


def test_core_has_memory_retriever(tmp_path):
    memory_path = tmp_path / "memories.json"

    elara = ElaraCore(memory_path=memory_path)

    elara.memory.save(
        Memory(content="Noman is building ELARA.")
    )

    results = elara.memory_retriever.search("building")

    assert len(results) == 1
    assert results[0].content == "Noman is building ELARA."
