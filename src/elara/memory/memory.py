from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass(frozen=True)
class Memory:
    content: str
    memory_type: str = "long_term"
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class MemoryStore:
    def __init__(self) -> None:
        self._memories: list[Memory] = []

    def save(self, memory: Memory) -> None:
        self._memories.append(memory)

    def all(self) -> list[Memory]:
        return list(self._memories)

    def clear(self) -> None:
        self._memories.clear()
