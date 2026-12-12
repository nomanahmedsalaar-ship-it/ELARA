from elara.memory import Memory, MemoryStore
from elara.memory.writer import MemoryWriter
from elara.memory.working import WorkingMemory


def test_memory_store_starts_empty():
    store = MemoryStore()

    assert store.all() == []


def test_memory_store_saves_memory():
    store = MemoryStore()
    memory = Memory(content="ELARA remembers this.")

    store.save(memory)

    assert store.all() == [memory]


def test_memory_store_preserves_order():
    store = MemoryStore()

    first = Memory(content="First memory")
    second = Memory(content="Second memory")

    store.save(first)
    store.save(second)

    assert store.all() == [first, second]


def test_memory_store_clear():
    store = MemoryStore()

    store.save(Memory(content="Temporary memory"))
    store.clear()

    assert store.all() == []
from time import sleep

from elara.memory import Memory


def test_memories_get_independent_timestamps():
    first = Memory(content="First")
    sleep(0.001)
    second = Memory(content="Second")

    assert first.created_at < second.created_at



def test_memory_store_persists_and_reloads(tmp_path):
    path = tmp_path / "nested" / "memories.json"
    memory = Memory(content="Persist across restarts", category="preference")

    MemoryStore(path).save(memory)

    restored = MemoryStore(path)
    assert restored.all() == [memory]


def test_memory_store_clear_persists(tmp_path):
    path = tmp_path / "memories.json"
    store = MemoryStore(path)
    store.save(Memory(content="Temporary"))
    store.clear()

    assert MemoryStore(path).all() == []


def test_memory_store_rejects_corrupt_json(tmp_path):
    import pytest

    path = tmp_path / "memories.json"
    path.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(ValueError, match="Unable to read ELARA memory file"):
        MemoryStore(path)


def test_memory_store_uses_private_file_permissions_on_posix(tmp_path):
    import os
    import stat
    import pytest

    if os.name == "nt":
        pytest.skip("POSIX file permission bits are not available on Windows")

    path = tmp_path / "memories.json"
    MemoryStore(path).save(Memory(content="Private"))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_working_memory_persists_across_restarts(tmp_path):
    path = tmp_path / "working.json"
    memory = WorkingMemory(file_path=path)
    memory.add("user", "Remember this for the current session")
    memory.add("assistant", "I will keep it in working memory")

    restored = WorkingMemory(file_path=path)
    entries = restored.get_entries()
    assert [entry.role for entry in entries] == ["user", "assistant"]
    assert entries[0].content == "Remember this for the current session"


def test_working_memory_clear_persists(tmp_path):
    path = tmp_path / "working.json"
    memory = WorkingMemory(file_path=path)
    memory.add("user", "Temporary context")
    memory.clear()

    assert WorkingMemory(file_path=path).get_entries() == []


def test_memory_store_merges_updates_from_stale_instances(tmp_path):
    path = tmp_path / "shared-memories.json"
    first_process = MemoryStore(path)
    second_process = MemoryStore(path)

    first_process.save(Memory(content="Saved by process one"))
    second_process.save(Memory(content="Saved by process two"))

    assert [item.content for item in first_process.all()] == [
        "Saved by process one",
        "Saved by process two",
    ]


def test_working_memory_merges_updates_from_stale_instances(tmp_path):
    path = tmp_path / "shared-working.json"
    first_process = WorkingMemory(file_path=path)
    second_process = WorkingMemory(file_path=path)

    first_process.add("user", "Saved by process one")
    second_process.add("assistant", "Saved by process two")

    assert [item.content for item in first_process.get_entries()] == [
        "Saved by process one",
        "Saved by process two",
    ]



def test_memory_writer_persists_source_and_provenance(tmp_path):
    path = tmp_path / "memories.json"
    writer = MemoryWriter(MemoryStore(path))
    writer.save(
        "User prefers concise answers",
        category="preferences",
        source="conversation",
        provenance="explicit_user_request",
    )

    restored = MemoryStore(path).all()
    assert len(restored) == 1
    assert restored[0].source == "conversation"
    assert restored[0].provenance == "explicit_user_request"


def test_memory_store_migrates_legacy_entries_without_provenance(tmp_path):
    import json

    path = tmp_path / "legacy.json"
    path.write_text(
        json.dumps(
            [{
                "content": "Legacy memory",
                "memory_type": "long_term",
                "category": "profile",
                "created_at": "2026-01-01T00:00:00+00:00",
            }]
        ),
        encoding="utf-8",
    )

    memory = MemoryStore(path).all()[0]
    assert memory.content == "Legacy memory"
    assert memory.source == "legacy_unknown"
    assert memory.provenance == "legacy_unattributed"
