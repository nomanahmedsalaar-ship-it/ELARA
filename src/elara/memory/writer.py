import threading
from elara.memory import Memory, MemoryStore


class MemoryWriter:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store
        self._lock = threading.RLock()

    def save(
        self,
        content: str,
        memory_type: str = "long_term",
        category: str = "profile",
        source: str = "conversation",
        provenance: str = "explicit_user_statement",
    ) -> None:
        normalized_content = content.strip()

        if not normalized_content:
            return

        with self._lock:
            # Both the duplicate check and the save must be atomic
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
                    source=source,
                    provenance=provenance,
                )
            )