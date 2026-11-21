import json
import os
import fcntl
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import threading


@dataclass
class WorkingMemoryEntry:
    """A single entry in working memory."""
    role: str  # "user" | "assistant" | "system"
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
        self.max_entries = max_entries
        self.max_tokens = max_tokens
        self._entries: list[WorkingMemoryEntry] = []
        self._lock = threading.RLock()
        self._file_path = file_path
        if self._file_path is not None:
            self._load()

    def add(self, role: str, content: str, metadata: dict[str, Any] | None = None) -> None:
        """Add an entry to working memory."""
        with self._lock:
            entry = WorkingMemoryEntry(
                role=role,
                content=content,
                metadata=metadata or {},
            )
            self._entries.append(entry)
            self._trim()
            self._persist()

    def _trim(self) -> None:
        """Trim entries to stay within window limits."""
        # Trim by entry count
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries:]

        # Trim by token estimate (rough: 1 token ≈ 4 chars)
        if self.max_tokens is not None:
            total_chars = sum(len(e.content) for e in self._entries)
            estimated_tokens = total_chars // 4
            while estimated_tokens > self.max_tokens and len(self._entries) > 1:
                self._entries.pop(0)
                total_chars = sum(len(e.content) for e in self._entries)
                estimated_tokens = total_chars // 4
        self._persist()

    def get_entries(self) -> list[WorkingMemoryEntry]:
        with self._lock:
            return list(self._entries)

    def get_recent(self, n: int) -> list[WorkingMemoryEntry]:
        with self._lock:
            return self._entries[-n:] if n > 0 else []

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
        self._persist()

    def to_context_string(self) -> str:
        """Format as conversation context string."""
        with self._lock:
            if not self._entries:
                return ""
            lines = []
            for entry in self._entries:
                role_label = entry.role.capitalize()
                lines.append(f"{role_label}: {entry.content}")
            return "\n".join(lines)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def __bool__(self) -> bool:
        with self._lock:
            return bool(self._entries)

    def _entry_to_dict(self, entry: WorkingMemoryEntry) -> dict:
        return {
            "role": entry.role,
            "content": entry.content,
            "timestamp": entry.timestamp.isoformat(),
            "metadata": entry.metadata,
        }

    def _load(self) -> None:
        """Load persisted entries from file."""
        if self._file_path is None or not self._file_path.exists():
            return
        with self._lock:
            # Acquire file lock for reading
            fd = os.open(str(self._file_path), os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_SH)
                data = json.loads(
                    os.read(fd, os.path.getsize(self._file_path)).decode("utf-8")
                )
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
            self._entries = [
                WorkingMemoryEntry(
                    role=item["role"],
                    content=item["content"],
                    timestamp=datetime.fromisoformat(item["timestamp"]),
                    metadata=item.get("metadata", {}),
                )
                for item in data
            ]

    def _persist(self) -> None:
        """Persist current entries to file atomically."""
        if self._file_path is None:
            return
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            data = [self._entry_to_dict(e) for e in self._entries]
            content = json.dumps(data, indent=2).encode("utf-8")
            # Atomic write: write to temp file, fsync, then atomic rename
            tmp_path = self._file_path.with_suffix(self._file_path.suffix + ".tmp")
            fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                os.write(fd, content)
                os.fsync(fd)
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
            os.replace(tmp_path, str(self._file_path))