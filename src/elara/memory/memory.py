import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from elara.memory.profile import MemoryProfile


@dataclass(frozen=True)
class Memory:
    content: str
    memory_type: str = "long_term"
    category: str = "profile"
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class MemoryStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._memories: list[Memory] = []

        if self.path is not None:
            self._load()

    def save(self, memory: Memory) -> None:
        self._memories.append(memory)
        self._persist()

    def all(self) -> list[Memory]:
        return list(self._memories)

    def profile(self) -> MemoryProfile:
        return MemoryProfile.from_memories(self._memories)

    def clear(self) -> None:
        self._memories.clear()
        self._persist()

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return

        data = json.loads(
            self.path.read_text(encoding="utf-8")
        )

        self._memories = [
            Memory(
                content=item["content"],
                memory_type=item.get(
                    "memory_type",
                    "long_term",
                ),
                category=item.get(
                    "category",
                    "profile",
                ),
                created_at=datetime.fromisoformat(
                    item["created_at"]
                ),
            )
            for item in data
        ]

    def _persist(self) -> None:
        if self.path is None:
            return

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        data = [
            {
                "content": memory.content,
                "memory_type": memory.memory_type,
                "category": memory.category,
                "created_at": memory.created_at.isoformat(),
            }
            for memory in self._memories
        ]

        self.path.write_text(
            json.dumps(data, indent=2),
            encoding="utf-8",
        )
