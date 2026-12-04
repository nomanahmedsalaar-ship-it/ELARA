"""SessionManager — high-level session lifecycle and search."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from elara.events import DomainEvent, EventBus, get_event_bus
from elara.sessions.session import Session, SessionMessage, SessionState, SessionTurn
from elara.sessions.store import SessionStore

logger = logging.getLogger("elara.sessions.manager")


@dataclass(frozen=True)
class SessionSummary:
    """Summarized session for listing."""

    id: str
    title: str
    state: str
    message_count: int
    turn_count: int
    created_at: str
    updated_at: str
    summary: str
    tags: list[str]


class SessionManager:
    """Manages session lifecycle, persistence, and search."""

    def __init__(
        self,
        store: SessionStore | None = None,
        event_bus: EventBus | None = None,
        auto_summarize: bool = True,
        restore_current: bool = True,
    ) -> None:
        self.store = store or SessionStore()
        self._event_bus = event_bus or get_event_bus()
        self.auto_summarize = auto_summarize
        self._current_session: Session | None = None
        if restore_current:
            recent = self.store.get_recent_active(limit=1)
            if recent:
                self._current_session = recent[0]

    # ---------------------------------------------------------------------
    # Session lifecycle
    # ---------------------------------------------------------------------

    def create_session(
        self,
        title: str = "",
        metadata: dict[str, Any] | None = None,
        tags: list[str] | None = None,
    ) -> Session:
        """Create a new session."""
        session = Session(
            title=title or f"Session {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
            metadata=metadata or {},
            tags=tags or [],
        )
        self.store.create(session)
        self._current_session = session

        self._emit(
            DomainEvent(
                event_type="session.created",
                source="sessions.manager",
                message=f"Created session: {session.title}",
                metadata={"session_id": session.id, "title": session.title},
            )
        )
        logger.info("Created session: %s (%s)", session.title, session.id)
        return session

    def get_session(self, session_id: str) -> Session | None:
        """Get a session by ID."""
        return self.store.get(session_id)

    def get_current(self) -> Session | None:
        """Get the current active session."""
        return self._current_session

    def set_current(self, session_id: str) -> Session | None:
        """Set the current session by ID."""
        session = self.get_session(session_id)
        if session:
            self._current_session = session
        return session

    def resume_session(self, session_id: str) -> Session:
        """Resume a paused/ended session."""
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")

        if session.state == SessionState.ENDED:
            session.resume()
        elif session.state == SessionState.PAUSED:
            session.resume()
        elif session.state == SessionState.ARCHIVED:
            session.resume()  # unarchive

        self.store.update(session)
        self._current_session = session

        self._emit(
            DomainEvent(
                event_type="session.resumed",
                source="sessions.manager",
                message=f"Resumed session: {session.title}",
                metadata={"session_id": session.id},
            )
        )
        return session

    def pause_session(self, session_id: str) -> Session:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")
        session.pause()
        self.store.update(session)
        self._emit_event("session.paused", session)
        return session

    def end_session(self, session_id: str) -> Session:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")
        session.end()
        self.store.update(session)
        if self._current_session and self._current_session.id == session_id:
            self._current_session = None
        self._emit_event("session.ended", session)
        return session

    def archive_session(self, session_id: str) -> Session:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")
        session.archive()
        self.store.update(session)
        self._emit_event("session.archived", session)
        return session

    def delete_session(self, session_id: str) -> bool:
        if self._current_session and self._current_session.id == session_id:
            self._current_session = None
        result = self.store.delete(session_id)
        if result:
            self._emit(
                DomainEvent(
                    event_type="session.deleted",
                    source="sessions.manager",
                    message=f"Deleted session: {session_id}",
                    metadata={"session_id": session_id},
                )
            )
        return result

    # ---------------------------------------------------------------------
    # Message / Turn operations
    # ---------------------------------------------------------------------

    def add_user_message(
        self, session_id: str, content: str, metadata: dict[str, Any] | None = None
    ) -> SessionMessage:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")

        msg = session.add_message("user", content, metadata)
        self.store.add_message(session_id, {
            "id": msg.id,
            "role": msg.role,
            "content": msg.content,
            "timestamp": msg.timestamp.isoformat(),
            "metadata": msg.metadata,
        })
        self.store.update(session)
        return msg

    def add_assistant_message(
        self, session_id: str, content: str, metadata: dict[str, Any] | None = None
    ) -> SessionMessage:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")

        msg = session.add_message("assistant", content, metadata)
        self.store.add_message(session_id, {
            "id": msg.id,
            "role": msg.role,
            "content": msg.content,
            "timestamp": msg.timestamp.isoformat(),
            "metadata": msg.metadata,
        })
        self.store.update(session)
        return msg

    def add_tool_message(
        self, session_id: str, content: str, metadata: dict[str, Any] | None = None
    ) -> SessionMessage:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")

        msg = session.add_message("tool", content, metadata)
        self.store.add_message(session_id, {
            "id": msg.id,
            "role": msg.role,
            "content": msg.content,
            "timestamp": msg.timestamp.isoformat(),
            "metadata": msg.metadata,
        })
        self.store.update(session)
        return msg

    def start_turn(self, session_id: str, user_content: str) -> SessionTurn:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")

        turn = session.start_turn(user_content)

        # Persist user message
        if turn.user_message:
            self.store.add_message(session_id, {
                "id": turn.user_message.id,
                "role": "user",
                "content": turn.user_message.content,
                "timestamp": turn.user_message.timestamp.isoformat(),
                "metadata": turn.user_message.metadata,
            })

        self.store.add_turn(session_id, {
            "id": turn.id,
            "user_message_id": turn.user_message.id if turn.user_message else None,
            "assistant_message_id": None,
            "tool_message_ids": [],
            "started_at": turn.started_at.isoformat(),
            "completed_at": None,
        })
        return turn

    def complete_turn(
        self,
        session_id: str,
        turn_id: str,
        assistant_content: str,
        tool_messages: list[SessionMessage] | None = None,
    ) -> SessionTurn | None:
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")

        turn = session.complete_turn(turn_id, assistant_content, tool_messages)
        if not turn:
            return None

        # Persist assistant message
        if turn.assistant_message:
            self.store.add_message(session_id, {
                "id": turn.assistant_message.id,
                "role": "assistant",
                "content": turn.assistant_message.content,
                "timestamp": turn.assistant_message.timestamp.isoformat(),
                "metadata": turn.assistant_message.metadata,
            })

        # Persist tool messages
        tool_ids = []
        if tool_messages:
            for tm in tool_messages:
                self.store.add_message(session_id, {
                    "id": tm.id,
                    "role": "tool",
                    "content": tm.content,
                    "timestamp": tm.timestamp.isoformat(),
                    "metadata": tm.metadata,
                })
                tool_ids.append(tm.id)

        self.store.update_turn(session_id, {
            "id": turn.id,
            "assistant_message_id": turn.assistant_message.id if turn.assistant_message else None,
            "tool_message_ids": tool_ids,
            "completed_at": turn.completed_at.isoformat() if turn.completed_at else None,
        })
        self.store.update(session)

        # Auto-summarize periodically
        if self.auto_summarize and session.turn_count % 5 == 0:
            self._generate_summary(session)

        return turn

    # ---------------------------------------------------------------------
    # Query
    # ---------------------------------------------------------------------

    def list_sessions(
        self,
        state: SessionState | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[SessionSummary]:
        sessions = self.store.list(state=state, limit=limit, offset=offset)
        return [
            SessionSummary(
                id=s.id,
                title=s.title,
                state=s.state.value,
                message_count=s.message_count,
                turn_count=s.turn_count,
                created_at=s.created_at.isoformat(),
                updated_at=s.updated_at.isoformat(),
                summary=s.summary,
                tags=s.tags,
            )
            for s in sessions
        ]

    def get_recent_active(self, limit: int = 10) -> list[SessionSummary]:
        return self.list_sessions(state=SessionState.ACTIVE, limit=limit)

    def get_recent_paused(self, limit: int = 10) -> list[SessionSummary]:
        return self.list_sessions(state=SessionState.PAUSED, limit=limit)

    # ---------------------------------------------------------------------
    # Search
    # ---------------------------------------------------------------------

    def search_messages(
        self, query: str, session_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Full-text search across messages."""
        return self.store.search(query, session_id, limit)

    def search_sessions(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Search sessions by content."""
        return self.store.search_sessions(query, limit)

    # ---------------------------------------------------------------------
    # Summarization
    # ---------------------------------------------------------------------

    def _generate_summary(self, session: Session) -> str:
        """Generate a summary from recent conversation. Placeholder for LLM-based summarization."""
        # This is a simple placeholder; real implementation would call an LLM
        recent_messages = session.messages[-10:]
        user_topics = [m.content[:50] for m in recent_messages if m.role == "user"]
        summary = f"Conversation with {len(user_topics)} user turns. Recent: {'; '.join(user_topics[:3])}"
        session.update_summary(summary)
        self.store.update(session)
        return summary

    def summarize_session(self, session_id: str) -> str:
        """Generate/update session summary."""
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")
        return self._generate_summary(session)

    # ---------------------------------------------------------------------
    # Event emission
    # ---------------------------------------------------------------------

    def _emit_event(self, event_type: str, session: Session) -> None:
        self._emit(
            DomainEvent(
                event_type=event_type,
                source="sessions.manager",
                message=f"{event_type.split('.')[-1].title()} session: {session.title}",
                metadata={"session_id": session.id, "title": session.title},
            )
        )

    def _emit(self, event: DomainEvent) -> None:
        try:
            self._event_bus.publish(event)
        except Exception:
            logger.exception("Failed to emit session event")


# -------------------------------------------------------------------------
# Module-level convenience
# -------------------------------------------------------------------------

_manager: SessionManager | None = None


def get_session_manager() -> SessionManager:
    global _manager
    if _manager is None:
        _manager = SessionManager()
    return _manager


def set_session_manager(manager: SessionManager | None) -> None:
    global _manager
    _manager = manager