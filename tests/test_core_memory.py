from elara.core import ElaraCore
from elara.memory import Memory


def test_core_has_memory_retriever():
    elara = ElaraCore()

    elara.memory.save(
        Memory(content="Noman is building ELARA.")
    )

    results = elara.memory_retriever.search("building")

    assert len(results) == 1
    assert results[0].content == "Noman is building ELARA."
