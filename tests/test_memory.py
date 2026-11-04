from elara.memory import Memory, MemoryStore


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
