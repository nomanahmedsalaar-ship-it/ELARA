from elara.memory import Memory, MemoryStore


class MemoryWriter:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def save(
        self,
        content: str,
        memory_type: str = "long_term",
        category: str = "profile",
    ) -> None:
        normalized_content = content.strip()

        if not normalized_content:
            return

        if any(
            memory.content == normalized_content
            for memory in self.store.all()
        ):
            return

        self.store.save(
            Memory(
                content=normalized_content,
                memory_type=memory_type,
                category=category,
            )
        )
