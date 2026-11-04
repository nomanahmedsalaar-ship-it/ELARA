from elara.memory import Memory, MemoryStore


def test_memory_store_persists_memories(tmp_path):
    path = tmp_path / "memories.json"

    first_store = MemoryStore(path=path)
    first_store.save(
        Memory(content="Noman is building ELARA.")
    )

    second_store = MemoryStore(path=path)

    assert second_store.all()[0].content == "Noman is building ELARA."
