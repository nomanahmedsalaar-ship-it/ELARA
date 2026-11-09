import json
import os
import tempfile
import threading
import fcntl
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
        self._lock = threading.RLock()

        if self.path is not None:
            self._load()

    def save(self, memory: Memory) -> None:
        with self._lock:
            self._memories.append(memory)
            self._persist()

    def all(self) -> list[Memory]:
        with self._lock:
            return list(self._memories)

    def profile(self) -> MemoryProfile:
        with self._lock:
            return MemoryProfile.from_memories(self._memories)

    def clear(self) -> None:
        with self._lock:
            self._memories.clear()
            self._persist()

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return

        with self._lock:
            # Acquire file lock for reading
            fd = os.open(str(self.path), os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_SH)
                data = json.loads(
                    os.read(fd, os.path.getsize(self.path)).decode("utf-8")
                )
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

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

        with self._lock:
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

            content = json.dumps(data, indent=2).encode("utf-8")
            # Atomic write: write to temp file, fsync, then atomic rename
            tmp_path = self.path.with_suffix(".tmp")
            fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                os.write(fd, content)
                os.fsync(fd)
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
            os.replace(tmp_path, str(self.path))