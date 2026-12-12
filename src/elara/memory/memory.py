"""Small, durable memory store with cross-platform file locking."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from elara.memory.profile import MemoryProfile


@dataclass(frozen=True)
class Memory:
    content: str
    memory_type: str = "long_term"
    category: str = "profile"
    source: str = "unknown"
    provenance: str = "legacy_or_unspecified"
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class MemoryStore:
    """JSON-backed memory store safe to use on Windows, macOS, and Linux."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._memories: list[Memory] = []
        self._lock = threading.RLock()

        if self.path is not None:
            self._load()

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        """Lock a stable sidecar file; the data file itself is atomically replaced."""
        if self.path is None:
            yield
            return

        lock_path = self.path.with_name(self.path.name + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            if os.name == "nt":
                import msvcrt

                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"\0")
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def save(self, memory: Memory) -> None:
        with self._lock:
            if self.path is None:
                self._memories.append(memory)
                return
            # Refresh while holding the inter-process lock so separate ELARA
            # processes cannot overwrite each other's newly saved memories.
            with self._file_lock():
                self._load_unlocked()
                self._memories.append(memory)
                self._write_unlocked()

    def all(self) -> list[Memory]:
        with self._lock:
            if self.path is not None:
                with self._file_lock():
                    self._load_unlocked()
            return list(self._memories)

    def profile(self) -> MemoryProfile:
        with self._lock:
            if self.path is not None:
                with self._file_lock():
                    self._load_unlocked()
            return MemoryProfile.from_memories(self._memories)

    def clear(self) -> None:
        with self._lock:
            self._memories.clear()
            if self.path is None:
                return
            with self._file_lock():
                self._write_unlocked()

    def _load(self) -> None:
        if self.path is None:
            return
        with self._lock, self._file_lock():
            self._load_unlocked()

    def _load_unlocked(self) -> None:
        if self.path is None:
            return
        if not self.path.exists():
            self._memories = []
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"Unable to read ELARA memory file: {self.path}"
            ) from exc
        if not isinstance(data, list):
            raise ValueError("ELARA memory file must contain a JSON list")

        loaded: list[Memory] = []
        for item in data:
            if not isinstance(item, dict) or not isinstance(item.get("content"), str):
                raise ValueError("ELARA memory file contains an invalid entry")
            loaded.append(
                Memory(
                    content=item["content"],
                    memory_type=item.get("memory_type", "long_term"),
                    category=item.get("category", "profile"),
                    source=item.get("source", "legacy_unknown"),
                    provenance=item.get("provenance", "legacy_unattributed"),
                    created_at=datetime.fromisoformat(item["created_at"]),
                )
            )
        self._memories = loaded

    def _persist(self) -> None:
        if self.path is None:
            return
        with self._file_lock():
            self._write_unlocked()

    def _write_unlocked(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = [
            {
                "content": memory.content,
                "memory_type": memory.memory_type,
                "category": memory.category,
                "source": memory.source,
                "provenance": memory.provenance,
                "created_at": memory.created_at.isoformat(),
            }
            for memory in self._memories
        ]
        encoded = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{self.path.name}.",
            suffix=".tmp",
            dir=self.path.parent,
        )
        try:
            if os.name != "nt":
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as temporary_file:
                temporary_file.write(encoded)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_name, self.path)
            if os.name != "nt":
                directory_fd = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            raise
