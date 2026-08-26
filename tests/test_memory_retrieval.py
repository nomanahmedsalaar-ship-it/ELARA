from elara.memory import Memory, MemoryRetriever, MemoryStore


def test_retriever_finds_matching_memory():
    store = MemoryStore()
    store.save(Memory(content="Noman is building ELARA."))
    store.save(Memory(content="ELARA is a personal AI operating layer."))

    retriever = MemoryRetriever(store)

    results = retriever.search("building")

    assert len(results) == 1
    assert results[0].content == "Noman is building ELARA."


def test_retriever_is_case_insensitive():
    store = MemoryStore()
    store.save(Memory(content="ELARA is online."))

    retriever = MemoryRetriever(store)

    results = retriever.search("elara")

    assert len(results) == 1


def test_retriever_returns_multiple_matches():
    store = MemoryStore()
    store.save(Memory(content="ELARA uses memory."))
    store.save(Memory(content="Memory is persistent."))
    store.save(Memory(content="The weather is clear."))

    retriever = MemoryRetriever(store)

    results = retriever.search("memory")

    assert len(results) == 2


def test_retriever_empty_query_returns_empty():
    store = MemoryStore()
    store.save(Memory(content="Some memory"))

    retriever = MemoryRetriever(store)

    assert retriever.search("") == []
    assert retriever.search("   ") == []
