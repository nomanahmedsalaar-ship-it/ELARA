from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
import json
import math
import threading

from elara.memory import Memory


@dataclass
class SemanticMemoryEntry:
    """A semantic memory entry with vector embedding."""
    id: str = field(default_factory=lambda: uuid4().hex)
    content: str = ""
    embedding: list[float] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    source_memory_id: str | None = None  # Link to original Memory


class SemanticMemory:
    """Semantic memory with vector embeddings for similarity search."""

    def __init__(
        self,
        embedding_provider: Any = None,
        embedding_dim: int = 384,
        max_entries: int = 50000,
    ) -> None:
        self.embedding_provider = embedding_provider
        self.embedding_dim = embedding_dim
        self.max_entries = max_entries
        self._entries: dict[str, SemanticMemoryEntry] = {}  # id -> entry
        self._lock = threading.RLock()

    def _get_embedding(self, text: str) -> list[float]:
        """Generate embedding for text. Uses provider if available, otherwise zero vector."""
        if self.embedding_provider is not None:
            try:
                # Try to use the provider's embed method
                if hasattr(self.embedding_provider, 'embed'):
                    return self.embedding_provider.embed(text)
                elif hasattr(self.embedding_provider, 'generate_embedding'):
                    return self.embedding_provider.generate_embedding(text)
            except Exception:
                pass
        # Fallback: deterministic hash-based pseudo-embedding (for testing/fallback)
        return self._hash_embedding(text)

    def _hash_embedding(self, text: str) -> list[float]:
        """Deterministic pseudo-embedding using hash (fallback only)."""
        import hashlib
        hash_bytes = hashlib.md5(text.encode()).digest()
        # Expand 16 bytes to embedding_dim using simple expansion
        result = []
        for i in range(self.embedding_dim):
            byte_idx = i % 16
            result.append((hash_bytes[byte_idx] / 255.0) * 2 - 1)
        return result

    @staticmethod
    def cosine_similarity(a: list[float], b: list[float]) -> float:
        """Compute cosine similarity between two vectors."""
        if len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(y * y for y in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    def add(
        self,
        content: str,
        metadata: dict | None = None,
        source_memory_id: str | None = None,
    ) -> str:
        """Add content to semantic memory with embedding."""
        with self._lock:
            embedding = self._get_embedding(content)
            entry = SemanticMemoryEntry(
                content=content,
                embedding=embedding,
                metadata=metadata or {},
                source_memory_id=source_memory_id,
            )
            self._entries[entry.id] = entry
            self._trim()
            return entry.id

    def add_from_memory(self, memory, metadata: dict | None = None) -> str:
        """Add from existing Memory object."""
        meta = metadata or {}
        meta.update({
            "memory_type": memory.memory_type,
            "category": memory.category,
            "created_at": memory.created_at.isoformat(),
        })
        return self.add(
            content=memory.content,
            metadata=meta,
            source_memory_id=memory.id if hasattr(memory, 'id') else None,
        )

    def search(
        self,
        query: str,
        top_k: int = 10,
        threshold: float = 0.0,
        filter_metadata: dict | None = None,
    ) -> list[dict]:
        """Search semantic memory by similarity."""
        with self._lock:
            query_embedding = self._get_embedding(query)

            scored = []
            for entry in self._entries.values():
                # Filter by metadata if provided
                if filter_metadata:
                    match = True
                    for k, v in filter_metadata.items():
                        if entry.metadata.get(k) != v:
                            match = False
                            break
                    if not match:
                        continue

                similarity = self.cosine_similarity(query_embedding, entry.embedding)
                if similarity >= threshold:
                    scored.append((similarity, entry))

            scored.sort(key=lambda x: x[0], reverse=True)

            return [
                {
                    "id": entry.id,
                    "content": entry.content,
                    "similarity": similarity,
                    "metadata": entry.metadata,
                    "created_at": entry.created_at.isoformat(),
                }
                for similarity, entry in scored[:top_k]
            ]

    def get_by_id(self, entry_id: str) -> dict | None:
        with self._lock:
            entry = self._entries.get(entry_id)
            if entry is None:
                return None
            return {
                "id": entry.id,
                "content": entry.content,
                "embedding": entry.embedding,
                "metadata": entry.metadata,
                "created_at": entry.created_at.isoformat(),
            }

    def _trim(self) -> None:
        if len(self._entries) > self.max_entries:
            # Snapshot keys before mutation to avoid KeyError race
            sorted_ids = sorted(
                self._entries.keys(),
                key=lambda k: self._entries[k].created_at,
            )
            to_delete = sorted_ids[:len(self._entries) - self.max_entries]
            for old_id in to_delete:
                self._entries.pop(old_id, None)  # No KeyError if already gone

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()