"""Todo list management tool for ELARA."""

from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


@dataclass
class TodoItem:
    """A single todo item."""

    id: str
    content: str
    completed: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: str | None = None
    priority: int = 0  # Higher = more important
    tags: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


class TodoListTool(Tool):
    name = "todo_list"
    description = (
        "Manage a persistent task list with priorities, tags, and completion tracking. "
        "Useful for multi-step work tracking."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.storage_path = self.workspace / ".elara_todos.json"
        self._todos: dict[str, TodoItem] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for item_data in data:
                    item = TodoItem(**item_data)
                    self._todos[item.id] = item
            except Exception:
                pass  # Start fresh on corruption

    def _save(self) -> None:
        try:
            data = [
                {
                    "id": item.id,
                    "content": item.content,
                    "completed": item.completed,
                    "created_at": item.created_at,
                    "completed_at": item.completed_at,
                    "priority": item.priority,
                    "tags": item.tags,
                    "metadata": item.metadata,
                }
                for item in self._todos.values()
            ]
            self.storage_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass  # Best effort

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: add, list, complete, uncomplete, remove, clear, update, stats",
                    required=True,
                ),
                ToolParameter(
                    name="id",
                    type="string",
                    description="Todo item ID (for complete, uncomplete, remove, update)",
                    required=False,
                ),
                ToolParameter(
                    name="content",
                    type="string",
                    description="Todo content (for add action)",
                    required=False,
                ),
                ToolParameter(
                    name="priority",
                    type="integer",
                    description="Priority level (higher = more important, default: 0)",
                    required=False,
                ),
                ToolParameter(
                    name="tags",
                    type="array",
                    description="List of tags for categorization",
                    required=False,
                ),
                ToolParameter(
                    name="filter",
                    type="string",
                    description="Filter: all, active, completed (default: all)",
                    required=False,
                ),
                ToolParameter(
                    name="sort",
                    type="string",
                    description="Sort: created, priority, alpha (default: created)",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "",
        id: str = "",
        content: str = "",
        priority: int = 0,
        tags: list | None = None,
        filter: str = "all",
        sort: str = "created",
        **arguments: Any,
    ) -> ToolResult:
        action = action.lower().strip()

        if action == "add":
            return self._add(content, priority, tags or [])
        elif action == "list":
            return self._list(filter, sort)
        elif action == "complete":
            return self._complete(id)
        elif action == "uncomplete":
            return self._uncomplete(id)
        elif action == "remove":
            return self._remove(id)
        elif action == "clear":
            return self._clear()
        elif action == "update":
            return self._update(id, content, priority, tags)
        elif action == "stats":
            return self._stats()
        else:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown action: {action}. Valid: add, list, complete, uncomplete, remove, clear, update, stats",
            )

    def _add(self, content: str, priority: int, tags: list) -> ToolResult:
        if not content.strip():
            return ToolResult(success=False, output="", error="Content cannot be empty")

        item = TodoItem(
            id=str(uuid.uuid4())[:8],
            content=content.strip(),
            priority=priority,
            tags=tags,
        )

        with self._lock:
            self._todos[item.id] = item
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "added",
                    "id": item.id,
                    "content": item.content,
                    "priority": item.priority,
                    "tags": item.tags,
                },
                indent=2,
            ),
        )

    def _list(self, filter: str, sort: str) -> ToolResult:
        with self._lock:
            items = list(self._todos.values())

        # Filter
        if filter == "active":
            items = [i for i in items if not i.completed]
        elif filter == "completed":
            items = [i for i in items if i.completed]

        # Sort
        if sort == "priority":
            items.sort(key=lambda x: (-x.priority, x.created_at))
        elif sort == "alpha":
            items.sort(key=lambda x: x.content.lower())
        else:  # created
            items.sort(key=lambda x: x.created_at)

        result = [
            {
                "id": item.id,
                "content": item.content,
                "completed": item.completed,
                "created_at": item.created_at,
                "completed_at": item.completed_at,
                "priority": item.priority,
                "tags": item.tags,
            }
            for item in items
        ]

        return ToolResult(success=True, output=json.dumps(result, indent=2))

    def _complete(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for complete")

        with self._lock:
            item = self._todos.get(id)
            if not item:
                return ToolResult(success=False, output="", error=f"Todo not found: {id}")

            if item.completed:
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {"action": "already_completed", "id": id, "content": item.content}, indent=2
                    ),
                )

            item.completed = True
            item.completed_at = datetime.now(timezone.utc).isoformat()
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {"action": "completed", "id": id, "content": item.content}, indent=2
            ),
        )

    def _uncomplete(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for uncomplete")

        with self._lock:
            item = self._todos.get(id)
            if not item:
                return ToolResult(success=False, output="", error=f"Todo not found: {id}")

            if not item.completed:
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {"action": "already_active", "id": id, "content": item.content}, indent=2
                    ),
                )

            item.completed = False
            item.completed_at = None
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {"action": "uncompleted", "id": id, "content": item.content}, indent=2
            ),
        )

    def _remove(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for remove")

        with self._lock:
            item = self._todos.pop(id, None)
            if not item:
                return ToolResult(success=False, output="", error=f"Todo not found: {id}")
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps({"action": "removed", "id": id, "content": item.content}, indent=2),
        )

    def _clear(self) -> ToolResult:
        with self._lock:
            completed = [i for i in self._todos.values() if i.completed]
            for item in completed:
                del self._todos[item.id]
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {"action": "cleared", "removed_count": len(completed)}, indent=2
            ),
        )

    def _update(
        self, id: str, content: str, priority: int, tags: list | None
    ) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for update")

        with self._lock:
            item = self._todos.get(id)
            if not item:
                return ToolResult(success=False, output="", error=f"Todo not found: {id}")

            if content.strip():
                item.content = content.strip()
            if priority != 0 or content.strip():
                item.priority = priority
            if tags is not None:
                item.tags = tags
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "updated",
                    "id": item.id,
                    "content": item.content,
                    "priority": item.priority,
                    "tags": item.tags,
                },
                indent=2,
            ),
        )

    def _stats(self) -> ToolResult:
        with self._lock:
            total = len(self._todos)
            completed = sum(1 for i in self._todos.values() if i.completed)
            active = total - completed

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "total": total,
                    "active": active,
                    "completed": completed,
                    "completion_rate": round(completed / total * 100, 1) if total > 0 else 0,
                },
                indent=2,
            ),
        )