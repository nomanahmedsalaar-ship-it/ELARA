from elara.memory import Memory, MemoryStore
from elara.memory.retriever import MemoryRetriever


def test_recall_query_returns_all_unique_memories(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My name is Noman.",
            memory_type="semantic",
        )
    )

    store.save(
        Memory(
            content="I am building ELARA.",
            memory_type="semantic",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search(
        "What do you remember about me?"
    )

    assert len(results) == 2
    assert results[0].content == "My name is Noman."
    assert results[1].content == "I am building ELARA."


def test_normal_question_still_uses_matching(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.json")

    store.save(
        Memory(
            content="My favorite programming language is Python.",
            memory_type="semantic",
        )
    )

    retriever = MemoryRetriever(store)

    results = retriever.search(
        "What is my favorite programming language?"
    )

    assert len(results) == 1
    assert (
        results[0].content
        == "My favorite programming language is Python."
    )
