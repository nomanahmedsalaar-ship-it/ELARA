"""Bounded in-context memory with optional cross-platform persistence."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


@dataclass
class WorkingMemoryEntry:
    """A single entry in working memory."""

    role: str
    content: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)


class WorkingMemory:
    """In-context working memory buffer with configurable window."""

    def __init__(
        self,
        max_entries: int = 20,
        max_tokens: int | None = None,
        file_path: Path | None = None,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        if max_tokens is not None and max_tokens < 1:
            raise ValueError("max_tokens must be at least 1")
        self.max_entries = max_entries
        self.max_tokens = max_tokens
        self._entries: list[WorkingMemoryEntry] = []
        self._lock = threading.RLock()
        self._file_path = Path(file_path) if file_path is not None else None
        if self._file_path is not None:
            self._load()

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        if self._file_path is None:
            yield
            return
        lock_path = self._file_path.with_name(self._file_path.name + ".lock")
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

    def add(self, role: str, content: str, metadata: dict[str, Any] | None = None) -> None:
        with self._lock:
            if self._file_path is None:
                self._entries.append(
                    WorkingMemoryEntry(role=role, content=content, metadata=metadata or {})
                )
                self._trim()
                return
            with self._file_lock():
                self._load_unlocked()
                self._entries.append(
                    WorkingMemoryEntry(role=role, content=content, metadata=metadata or {})
                )
                self._trim()
                self._write_unlocked()

    def _trim(self) -> None:
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries:]
        if self.max_tokens is not None:
            while (
                len(self._entries) > 1
                and sum(len(entry.content) for entry in self._entries) // 4
                > self.max_tokens
            ):
                self._entries.pop(0)

    def get_entries(self) -> list[WorkingMemoryEntry]:
        with self._lock:
            if self._file_path is not None:
                with self._file_lock():
                    self._load_unlocked()
            return list(self._entries)

    def get_recent(self, n: int) -> list[WorkingMemoryEntry]:
        with self._lock:
            return self._entries[-n:] if n > 0 else []

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            if self._file_path is None:
                return
            with self._file_lock():
                self._write_unlocked()

    def to_context_string(self) -> str:
        with self._lock:
            return "\n".join(
                f"{entry.role.capitalize()}: {entry.content}"
                for entry in self._entries
            )

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def __bool__(self) -> bool:
        return len(self) > 0

    @staticmethod
    def _entry_to_dict(entry: WorkingMemoryEntry) -> dict[str, Any]:
        return {
            "role": entry.role,
            "content": entry.content,
            "timestamp": entry.timestamp.isoformat(),
            "metadata": entry.metadata,
        }

    def _load(self) -> None:
        if self._file_path is None:
            return
        with self._lock, self._file_lock():
            self._load_unlocked()

    def _load_unlocked(self) -> None:
        if self._file_path is None or not self._file_path.exists():
            self._entries = []
            return
        try:
            data = json.loads(self._file_path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("working memory must be a JSON list")
            self._entries = [
                WorkingMemoryEntry(
                    role=item["role"],
                    content=item["content"],
                    timestamp=datetime.fromisoformat(item["timestamp"]),
                    metadata=item.get("metadata", {}),
                )
                for item in data
            ]
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"Unable to read ELARA working memory file: {self._file_path}"
            ) from exc

    def _persist(self) -> None:
        if self._file_path is None:
            return
        with self._lock, self._file_lock():
            self._write_unlocked()

    def _write_unlocked(self) -> None:
        if self._file_path is None:
            return
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        encoded = json.dumps(
            [self._entry_to_dict(entry) for entry in self._entries],
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{self._file_path.name}.",
            suffix=".tmp",
            dir=self._file_path.parent,
        )
        try:
            if os.name != "nt":
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as temporary_file:
                temporary_file.write(encoded)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_name, self._file_path)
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
