from elara.memory import Memory, MemoryStore
from elara.memory.query_intent import MemoryQueryIntent
from elara.memory.retriever import MemoryRetriever


def test_name_intent_retrieves_name_memory(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            category="name",
        )
    )
    store.save(
        Memory(
            content="My favorite programming language is Python.",
            category="preference",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_intent(
        MemoryQueryIntent(kind="name")
    )

    assert len(results) == 1
    assert results[0].content == "My name is Noman."


def test_preference_intent_retrieves_preference_memory(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My favorite programming language is Python.",
            category="preference",
        )
    )
    store.save(
        Memory(
            content="My name is Noman.",
            category="name",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_intent(
        MemoryQueryIntent(kind="preference")
    )

    assert len(results) == 1
    assert results[0].content == (
        "My favorite programming language is Python."
    )


def test_project_intent_retrieves_project_memory(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="I am building ELARA.",
            category="project",
        )
    )
    store.save(
        Memory(
            content="My favorite programming language is Python.",
            category="preference",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_intent(
        MemoryQueryIntent(kind="project")
    )

    assert len(results) == 1
    assert results[0].content == "I am building ELARA."


def test_hobby_intent_retrieves_hobby_memory(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My hobbies are gaming and technology.",
            category="hobby",
        )
    )
    store.save(
        Memory(
            content="My name is Noman.",
            category="name",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_intent(
        MemoryQueryIntent(kind="hobby")
    )

    assert len(results) == 1
    assert results[0].content == (
        "My hobbies are gaming and technology."
    )


def test_profile_intent_retrieves_all_profile_memories(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            category="name",
        )
    )
    store.save(
        Memory(
            content="I am building ELARA.",
            category="project",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search_by_intent(
        MemoryQueryIntent(kind="profile")
    )

    assert len(results) == 2
