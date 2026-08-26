from elara.memory import MemoryStore
from elara.memory.writer import MemoryWriter


def test_memory_writer_saves_memory(tmp_path):
    store = MemoryStore(path=tmp_path / "memories.json")
    writer = MemoryWriter(store)

    writer.save(
        "Noman's name is Noman.",
        memory_type="semantic",
    )

    memories = store.all()

    assert len(memories) == 1
    assert memories[0].content == "Noman's name is Noman."
    assert memories[0].memory_type == "semantic"


def test_memory_writer_ignores_empty_content(tmp_path):
    store = MemoryStore(path=tmp_path / "memories.json")
    writer = MemoryWriter(store)

    writer.save("   ")

    assert store.all() == []
