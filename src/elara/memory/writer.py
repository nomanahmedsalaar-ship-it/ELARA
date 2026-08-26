from elara.memory import Memory, MemoryStore


class MemoryWriter:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def save(
        self,
        content: str,
        memory_type: str = "long_term",
    ) -> None:
        if not content.strip():
            return

        self.store.save(
            Memory(
                content=content.strip(),
                memory_type=memory_type,
            )
        )
