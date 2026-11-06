"""Session Manager — persistent conversation sessions with resume capability.

Provides:
- SessionStore: SQLite + FTS5 persistence with full-text search
- SessionManager: lifecycle, messages, turns, summarization
- Session models: messages, turns, state machine (ACTIVE, PAUSED, ENDED, ARCHIVED)

Sessions survive process restarts and support:
- Resume from any point
- Full-text search across messages
- Automatic summarization
- Tagging and metadata
"""

from __future__ import annotations

from elara.sessions.manager import (
    SessionManager,
    SessionSummary,
    get_session_manager,
    set_session_manager,
)
from elara.sessions.session import Session, SessionMessage, SessionState, SessionTurn
from elara.sessions.store import SessionStore

__all__ = [
    "Session",
    "SessionMessage",
    "SessionState",
    "SessionTurn",
    "SessionStore",
    "SessionManager",
    "SessionSummary",
    "get_session_manager",
    "set_session_manager",
]