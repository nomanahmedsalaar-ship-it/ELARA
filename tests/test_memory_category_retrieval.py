from elara.memory import Memory, MemoryStore
from elara.memory.query_intent import MemoryQueryIntent
from elara.memory.retriever import MemoryRetriever


def test_search_by_category_returns_only_matching_memories(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            memory_type="semantic",
            category="name",
        )
    )
    store.save(
        Memory(
            content="I am building ELARA.",
            memory_type="semantic",
            category="project",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_category("name")

    assert len(results) == 1
    assert results[0].content == "My name is Noman."
    assert results[0].category == "name"


def test_name_intent_does_not_return_project_memory(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            memory_type="semantic",
            category="name",
        )
    )
    store.save(
        Memory(
            content="I am building ELARA.",
            memory_type="semantic",
            category="project",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_intent(
        MemoryQueryIntent(kind="name")
    )

    assert len(results) == 1
    assert results[0].content == "My name is Noman."


def test_project_intent_does_not_return_name_memory(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            memory_type="semantic",
            category="name",
        )
    )
    store.save(
        Memory(
            content="I am building ELARA.",
            memory_type="semantic",
            category="project",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_intent(
        MemoryQueryIntent(kind="project")
    )

    assert len(results) == 1
    assert results[0].content == "I am building ELARA."


def test_profile_intent_returns_all_categories(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            memory_type="semantic",
            category="name",
        )
    )
    store.save(
        Memory(
            content="I am building ELARA.",
            memory_type="semantic",
            category="project",
        )
    )
    store.save(
        Memory(
            content="My hobbies are gaming and technology.",
            memory_type="semantic",
            category="hobby",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_intent(
        MemoryQueryIntent(kind="profile")
    )

    assert len(results) == 3
    assert {memory.category for memory in results} == {
        "name",
        "project",
        "hobby",
    }
