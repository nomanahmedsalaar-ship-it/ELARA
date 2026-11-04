from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class WorkingMemoryEntry:
    """A single entry in working memory."""
    role: str  # "user" | "assistant" | "system"
    content: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)


class WorkingMemory:
    """In-context working memory buffer with configurable window."""

    def __init__(self, max_entries: int = 20, max_tokens: int | None = None) -> None:
        self.max_entries = max_entries
        self.max_tokens = max_tokens
        self._entries: list[WorkingMemoryEntry] = []

    def add(self, role: str, content: str, metadata: dict[str, Any] | None = None) -> None:
        """Add an entry to working memory."""
        entry = WorkingMemoryEntry(
            role=role,
            content=content,
            metadata=metadata or {},
        )
        self._entries.append(entry)
        self._trim()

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

    def get_entries(self) -> list[WorkingMemoryEntry]:
        return list(self._entries)

    def get_recent(self, n: int) -> list[WorkingMemoryEntry]:
        return self._entries[-n:] if n > 0 else []

    def clear(self) -> None:
        self._entries.clear()

    def to_context_string(self) -> str:
        """Format as conversation context string."""
        if not self._entries:
            return ""
        lines = []
        for entry in self._entries:
            role_label = entry.role.capitalize()
            lines.append(f"{role_label}: {entry.content}")
        return "\n".join(lines)

    def __len__(self) -> int:
        return len(self._entries)

    def __bool__(self) -> bool:
        return bool(self._entries)
