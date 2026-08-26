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
