"""Session data models and state management."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4


class SessionState(Enum):
    """Lifecycle state of a session."""

    ACTIVE = "active"
    PAUSED = "paused"
    ENDED = "ended"
    ARCHIVED = "archived"


@dataclass(frozen=True, kw_only=True)
class SessionMessage:
    """A single message in a session conversation."""

    id: str = field(default_factory=lambda: uuid4().hex[:12])
    role: str  # "user", "assistant", "system", "tool"
    content: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_user(self) -> bool:
        return self.role == "user"

    @property
    def is_assistant(self) -> bool:
        return self.role == "assistant"

    @property
    def is_tool(self) -> bool:
        return self.role == "tool"


@dataclass(frozen=True, kw_only=True)
class SessionTurn:
    """A complete turn: user message + assistant response + any tool calls."""

    id: str = field(default_factory=lambda: uuid4().hex[:12])
    user_message: SessionMessage | None = None
    assistant_message: SessionMessage | None = None
    tool_messages: list[SessionMessage] = field(default_factory=list)
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None

    def mark_completed(self) -> "SessionTurn":
        return SessionTurn(
            id=self.id,
            user_message=self.user_message,
            assistant_message=self.assistant_message,
            tool_messages=self.tool_messages,
            started_at=self.started_at,
            completed_at=datetime.now(timezone.utc),
        )


@dataclass
class Session:
    """A persistent conversation session with resume capability."""

    id: str = field(default_factory=lambda: uuid4().hex[:12])
    title: str = ""
    state: SessionState = SessionState.ACTIVE
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    ended_at: datetime | None = None
    messages: list[SessionMessage] = field(default_factory=list)
    turns: list[SessionTurn] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    tags: list[str] = field(default_factory=list)

    @property
    def message_count(self) -> int:
        return len(self.messages)

    @property
    def turn_count(self) -> int:
        return len(self.turns)

    @property
    def is_active(self) -> bool:
        return self.state == SessionState.ACTIVE

    def add_message(self, role: str, content: str, metadata: dict[str, Any] | None = None) -> SessionMessage:
        """Add a message to the session."""
        msg = SessionMessage(role=role, content=content, metadata=metadata or {})
        self.messages.append(msg)
        self.updated_at = datetime.now(timezone.utc)
        return msg

    def start_turn(self, user_content: str) -> SessionTurn:
        """Start a new turn with a user message."""
        user_msg = self.add_message("user", user_content)
        turn = SessionTurn(user_message=user_msg)
        self.turns.append(turn)
        return turn

    def complete_turn(self, turn_id: str, assistant_content: str, tool_messages: list[SessionMessage] | None = None) -> SessionTurn | None:
        """Complete a turn with assistant response."""
        for i, turn in enumerate(self.turns):
            if turn.id == turn_id:
                assistant_msg = self.add_message("assistant", assistant_content)
                completed = turn.mark_completed()
                # Replace with completed version
                self.turns[i] = SessionTurn(
                    id=completed.id,
                    user_message=completed.user_message,
                    assistant_message=assistant_msg,
                    tool_messages=tool_messages or [],
                    started_at=completed.started_at,
                    completed_at=completed.completed_at,
                )
                return self.turns[i]
        return None

    def add_tool_message(self, content: str, metadata: dict[str, Any] | None = None) -> SessionMessage:
        """Add a tool result message to the current turn."""
        msg = self.add_message("tool", content, metadata)
        if self.turns:
            current_turn = self.turns[-1]
            # We need to mutate, so create new turn with added tool message
            # Since SessionTurn is frozen, we'll just track in messages
            # The turn completion will capture all tool messages
        return msg

    def update_summary(self, summary: str) -> None:
        self.summary = summary
        self.updated_at = datetime.now(timezone.utc)

    def end(self) -> None:
        self.state = SessionState.ENDED
        self.ended_at = datetime.now(timezone.utc)
        self.updated_at = self.ended_at

    def pause(self) -> None:
        self.state = SessionState.PAUSED
        self.updated_at = datetime.now(timezone.utc)

    def resume(self) -> None:
        self.state = SessionState.ACTIVE
        self.updated_at = datetime.now(timezone.utc)

    def archive(self) -> None:
        self.state = SessionState.ARCHIVED
        self.updated_at = datetime.now(timezone.utc)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict for storage."""
        return {
            "id": self.id,
            "title": self.title,
            "state": self.state.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "timestamp": m.timestamp.isoformat(),
                    "metadata": m.metadata,
                }
                for m in self.messages
            ],
            "turns": [
                {
                    "id": t.id,
                    "user_message_id": t.user_message.id if t.user_message else None,
                    "assistant_message_id": t.assistant_message.id if t.assistant_message else None,
                    "tool_message_ids": [m.id for m in t.tool_messages],
                    "started_at": t.started_at.isoformat(),
                    "completed_at": t.completed_at.isoformat() if t.completed_at else None,
                }
                for t in self.turns
            ],
            "metadata": self.metadata,
            "summary": self.summary,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Session":
        """Deserialize from dict."""
        messages = []
        for m in data.get("messages", []):
            messages.append(
                SessionMessage(
                    id=m["id"],
                    role=m["role"],
                    content=m["content"],
                    timestamp=datetime.fromisoformat(m["timestamp"]),
                    metadata=m.get("metadata", {}),
                )
            )

        # Build message lookup
        msg_map = {m.id: m for m in messages}

        turns = []
        for t in data.get("turns", []):
            user_msg = msg_map.get(t["user_message_id"]) if t.get("user_message_id") else None
            assistant_msg = msg_map.get(t["assistant_message_id"]) if t.get("assistant_message_id") else None
            tool_msgs = [msg_map[tid] for tid in t.get("tool_message_ids", []) if tid in msg_map]
            turns.append(
                SessionTurn(
                    id=t["id"],
                    user_message=user_msg,
                    assistant_message=assistant_msg,
                    tool_messages=tool_msgs,
                    started_at=datetime.fromisoformat(t["started_at"]),
                    completed_at=datetime.fromisoformat(t["completed_at"]) if t.get("completed_at") else None,
                )
            )

        return cls(
            id=data["id"],
            title=data.get("title", ""),
            state=SessionState(data.get("state", "active")),
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"]),
            ended_at=datetime.fromisoformat(data["ended_at"]) if data.get("ended_at") else None,
            messages=messages,
            turns=turns,
            metadata=data.get("metadata", {}),
            summary=data.get("summary", ""),
            tags=data.get("tags", []),
        )