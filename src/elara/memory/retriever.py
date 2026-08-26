from elara.memory import Memory, MemoryStore


class MemoryRetriever:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def search(self, query: str) -> list[Memory]:
        query = query.strip().lower()

        if not query:
            return []

        return [
            memory
            for memory in self.store.all()
            if query in memory.content.lower()
        ]
