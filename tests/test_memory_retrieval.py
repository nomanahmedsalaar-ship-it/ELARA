from elara.memory import Memory, MemoryRetriever, MemoryStore


def test_retriever_matches_tokens() -> None:
    store = MemoryStore()
    store.save(Memory(content="Noman is building ELARA."))

    retriever = MemoryRetriever(store)

    results = retriever.search("What is Noman building?")

    assert len(results) == 1
    assert results[0].content == "Noman is building ELARA."


def test_retriever_ignores_irrelevant_memories() -> None:
    store = MemoryStore()
    store.save(Memory(content="Noman is building ELARA."))
    store.save(Memory(content="The weather is sunny today."))

    retriever = MemoryRetriever(store)

    results = retriever.search("What is Noman building?")

    assert len(results) == 1
    assert results[0].content == "Noman is building ELARA."


def test_retriever_ranks_best_match_first() -> None:
    store = MemoryStore()
    store.save(Memory(content="Noman likes technology."))
    store.save(Memory(content="Noman is building ELARA with AI technology."))

    retriever = MemoryRetriever(store)

    results = retriever.search("Noman building ELARA")

    assert len(results) == 2
    assert results[0].content == "Noman is building ELARA with AI technology."


def test_retriever_empty_query() -> None:
    store = MemoryStore()
    store.save(Memory(content="Noman is building ELARA."))

    retriever = MemoryRetriever(store)

    assert retriever.search("") == []
    assert retriever.search("   ") == []


def test_retriever_deduplicates_and_limits_results() -> None:
    store = MemoryStore()

    for _ in range(20):
        store.save(Memory(content="Noman is building ELARA."))

    for index in range(5):
        store.save(Memory(content=f"Noman uses technology project {index}."))

    retriever = MemoryRetriever(store)

    results = retriever.search("Noman ELARA technology")

    assert len(results) <= 8
    assert len({memory.content for memory in results}) == len(results)
    assert results[0].content == "Noman is building ELARA."
