"""Memory tool for ELARA - exposing memory system as a tool."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


@dataclass
class MemoryEntry:
    """A memory entry."""

    id: str
    content: str
    tags: tuple[str, ...] = ()
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict = field(default_factory=dict)


class MemoryTool(Tool):
    name = "memory"
    description = (
        "Access and manage the agent's long-term memory. Store, retrieve, search, and "
        "organize information persistently across sessions."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.storage_path = self.workspace / ".elara_memory.json"
        self._entries: dict[str, MemoryEntry] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for entry_data in data:
                    entry = MemoryEntry(
                        id=entry_data["id"],
                        content=entry_data["content"],
                        tags=tuple(entry_data.get("tags", [])),
                        created_at=entry_data.get("created_at", ""),
                        updated_at=entry_data.get("updated_at", ""),
                        metadata=entry_data.get("metadata", {}),
                    )
                    self._entries[entry.id] = entry
            except Exception:
                pass

    def _save(self) -> None:
        try:
            data = [
                {
                    "id": entry.id,
                    "content": entry.content,
                    "tags": list(entry.tags),
                    "created_at": entry.created_at,
                    "updated_at": entry.updated_at,
                    "metadata": entry.metadata,
                }
                for entry in self._entries.values()
            ]
            self.storage_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: store, retrieve, search, list, update, delete, tag",
                    required=True,
                ),
                ToolParameter(
                    name="id",
                    type="string",
                    description="Memory entry ID (for retrieve, update, delete, tag)",
                    required=False,
                ),
                ToolParameter(
                    name="content",
                    type="string",
                    description="Content to store (for store action)",
                    required=False,
                ),
                ToolParameter(
                    name="query",
                    type="string",
                    description="Search query (for search action)",
                    required=False,
                ),
                ToolParameter(
                    name="tags",
                    type="array",
                    description="Tags for filtering or tagging",
                    required=False,
                ),
                ToolParameter(
                    name="limit",
                    type="integer",
                    description="Maximum results (default: 10)",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "",
        id: str = "",
        content: str = "",
        query: str = "",
        tags: list | None = None,
        limit: int = 10,
        **arguments: Any,
    ) -> ToolResult:
        action = action.lower().strip()

        if action == "store":
            return self._store(content, tags or [])
        elif action == "retrieve":
            return self._retrieve(id)
        elif action == "search":
            return self._search(query, tags or [], limit)
        elif action == "list":
            return self._list(tags or [], limit)
        elif action == "update":
            return self._update(id, content, tags or [])
        elif action == "delete":
            return self._delete(id)
        elif action == "tag":
            return self._tag(id, tags or [])
        else:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown action: {action}. Valid: store, retrieve, search, list, update, delete, tag",
            )

    def _store(self, content: str, tags: list) -> ToolResult:
        if not content.strip():
            return ToolResult(success=False, output="", error="Content cannot be empty")

        import uuid
        entry = MemoryEntry(
            id=str(uuid.uuid4())[:8],
            content=content.strip(),
            tags=tuple(tags),
        )

        with self._lock:
            self._entries[entry.id] = entry
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "stored",
                    "id": entry.id,
                    "content": entry.content,
                    "tags": list(entry.tags),
                    "created_at": entry.created_at,
                },
                indent=2,
            ),
        )

    def _retrieve(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for retrieve")

        with self._lock:
            entry = self._entries.get(id)

        if not entry:
            return ToolResult(success=False, output="", error=f"Memory entry not found: {id}")

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "id": entry.id,
                    "content": entry.content,
                    "tags": list(entry.tags),
                    "created_at": entry.created_at,
                    "updated_at": entry.updated_at,
                    "metadata": entry.metadata,
                },
                indent=2,
            ),
        )

    def _search(self, query: str, tags: list, limit: int) -> ToolResult:
        if not query.strip():
            return ToolResult(success=False, output="", error="Query cannot be empty for search")

        query_lower = query.lower()
        tag_set = set(t.lower() for t in tags) if tags else None

        with self._lock:
            results = []
            for entry in self._entries.values():
                # Text match
                if query_lower not in entry.content.lower():
                    continue
                # Tag filter
                if tag_set and not tag_set.intersection(t.lower() for t in entry.tags):
                    continue
                results.append(entry)
                if len(results) >= limit:
                    break

        output = [
            {
                "id": e.id,
                "content": e.content,
                "tags": list(e.tags),
                "created_at": e.created_at,
                "updated_at": e.updated_at,
            }
            for e in results
        ]

        return ToolResult(success=True, output=json.dumps(output, indent=2))

    def _list(self, tags: list, limit: int) -> ToolResult:
        tag_set = set(t.lower() for t in tags) if tags else None

        with self._lock:
            results = []
            for entry in sorted(
                self._entries.values(), key=lambda e: e.updated_at, reverse=True
            ):
                if tag_set and not tag_set.intersection(t.lower() for t in entry.tags):
                    continue
                results.append(entry)
                if len(results) >= limit:
                    break

        output = [
            {
                "id": e.id,
                "content": e.content[:100] + ("..." if len(e.content) > 100 else ""),
                "tags": list(e.tags),
                "created_at": e.created_at,
                "updated_at": e.updated_at,
            }
            for e in results
        ]

        return ToolResult(success=True, output=json.dumps(output, indent=2))

    def _update(self, id: str, content: str, tags: list) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for update")

        with self._lock:
            entry = self._entries.get(id)

        if not entry:
            return ToolResult(success=False, output="", error=f"Memory entry not found: {id}")

        if not content.strip() and not tags:
            return ToolResult(success=False, output="", error="Nothing to update")

        with self._lock:
            if content.strip():
                entry.content = content.strip()
            if tags:
                entry.tags = tuple(tags)
            entry.updated_at = datetime.now(timezone.utc).isoformat()
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "updated",
                    "id": entry.id,
                    "content": entry.content,
                    "tags": list(entry.tags),
                    "updated_at": entry.updated_at,
                },
                indent=2,
            ),
        )

    def _delete(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for delete")

        with self._lock:
            entry = self._entries.get(id)

        if not entry:
            return ToolResult(success=False, output="", error=f"Memory entry not found: {id}")

        with self._lock:
            del self._entries[id]
            self._save()

        return ToolResult(
            success=True, output=json.dumps({"action": "deleted", "id": id}, indent=2)
        )

    def _tag(self, id: str, tags: list) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for tag")

        with self._lock:
            entry = self._entries.get(id)

        if not entry:
            return ToolResult(success=False, output="", error=f"Memory entry not found: {id}")

        if not tags:
            return ToolResult(success=False, output="", error="Tags cannot be empty")

        with self._lock:
            # Add new tags without duplicates
            existing = set(entry.tags)
            new_tags = existing.union(tags)
            entry.tags = tuple(new_tags)
            entry.updated_at = datetime.now(timezone.utc).isoformat()
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {"action": "tagged", "id": entry.id, "tags": list(entry.tags)}, indent=2
            ),
        )
