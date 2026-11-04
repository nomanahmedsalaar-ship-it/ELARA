from elara.memory import Memory, MemoryStore
from elara.memory.writer import MemoryWriter


def test_memory_writer_persists_category(tmp_path):
    path = tmp_path / "memory.json"

    store = MemoryStore(path=path)
    writer = MemoryWriter(store)

    writer.save(
        "My name is Noman.",
        memory_type="semantic",
        category="name",
    )

    reloaded = MemoryStore(path=path)
    memories = reloaded.all()

    assert len(memories) == 1
    assert memories[0].content == "My name is Noman."
    assert memories[0].memory_type == "semantic"
    assert memories[0].category == "name"


def test_memory_store_defaults_category_for_old_memory_format(tmp_path):
    path = tmp_path / "memory.json"

    path.write_text(
        '[{"content": "My name is Noman.", '
        '"memory_type": "semantic", '
        '"created_at": "2026-01-01T00:00:00+00:00"}]',
        encoding="utf-8",
    )

    store = MemoryStore(path=path)
    memories = store.all()

    assert len(memories) == 1
    assert memories[0].category == "profile"


def test_writer_keeps_categories_separate(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")
    writer = MemoryWriter(store)

    writer.save(
        "My name is Noman.",
        memory_type="semantic",
        category="name",
    )

    writer.save(
        "I am building ELARA.",
        memory_type="semantic",
        category="project",
    )

    memories = store.all()

    assert len(memories) == 2
    assert memories[0].category == "name"
    assert memories[1].category == "project"
