"""Session Manager contracts."""

from __future__ import annotations

import abc
from typing import Any

from elara.contracts.interface import Interface

__all__ = [
    "ISessionManager",
    "ISessionStore",
    "Session",
    "SessionState",
    "SessionMessage",
]


class ISessionStore(Interface, metaclass=abc.ABCMeta):
    """Persistence layer for sessions."""

    @abc.abstractmethod
    def create(self, session: Session) -> Session:
        ...

    @abc.abstractmethod
    def get(self, session_id: str) -> Session | None:
        ...

    @abc.abstractmethod
    def update(self, session: Session) -> Session:
        ...

    @abc.abstractmethod
    def delete(self, session_id: str) -> bool:
        ...

    @abc.abstractmethod
    def list(
        self,
        state: SessionState | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Session]:
        ...

    @abc.abstractmethod
    def search(self, query: str, session_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        ...

    @abc.abstractmethod
    def search_sessions(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        ...


class ISessionManager(Interface, metaclass=abc.ABCMeta):
    """High-level session lifecycle and search."""

    @abc.abstractmethod
    def create_session(
        self,
        title: str = "",
        metadata: dict[str, Any] | None = None,
        tags: list[str] | None = None,
    ) -> Session:
        ...

    @abc.abstractmethod
    def get_session(self, session_id: str) -> Session | None:
        ...

    @abc.abstractmethod
    def get_current(self) -> Session | None:
        ...

    @abc.abstractmethod
    def set_current(self, session_id: str) -> Session | None:
        ...

    @abc.abstractmethod
    def resume_session(self, session_id: str) -> Session:
        ...

    @abc.abstractmethod
    def pause_session(self, session_id: str) -> Session:
        ...

    @abc.abstractmethod
    def end_session(self, session_id: str) -> Session:
        ...

    @abc.abstractmethod
    def archive_session(self, session_id: str) -> Session:
        ...

    @abc.abstractmethod
    def delete_session(self, session_id: str) -> bool:
        ...

    @abc.abstractmethod
    def add_user_message(
        self, session_id: str, content: str, metadata: dict[str, Any] | None = None
    ) -> SessionMessage:
        ...

    @abc.abstractmethod
    def add_assistant_message(
        self, session_id: str, content: str, metadata: dict[str, Any] | None = None
    ) -> SessionMessage:
        ...

    @abc.abstractmethod
    def add_tool_message(
        self, session_id: str, content: str, metadata: dict[str, Any] | None = None
    ) -> SessionMessage:
        ...

    @abc.abstractmethod
    def start_turn(self, session_id: str, user_content: str) -> Any:  # SessionTurn
        ...

    @abc.abstractmethod
    def complete_turn(
        self,
        session_id: str,
        turn_id: str,
        assistant_content: str,
        tool_messages: list[SessionMessage] | None = None,
    ) -> Any | None:  # SessionTurn
        ...

    @abc.abstractmethod
    def list_sessions(
        self,
        state: SessionState | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Any]:  # list[SessionSummary]
        ...

    @abc.abstractmethod
    def search_messages(
        self, query: str, session_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        ...

    @abc.abstractmethod
    def search_sessions(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        ...

    @abc.abstractmethod
    def summarize_session(self, session_id: str) -> str:
        ...


# Re-export for convenience (actual definitions in sessions.session)
class Session:  # type: ignore[no-redef]
    """Type alias - actual implementation in elara.sessions.session.Session"""
    pass


class SessionState:  # type: ignore[no-redef]
    """Type alias - actual implementation in elara.sessions.session.SessionState"""
    pass


class SessionMessage:  # type: ignore[no-redef]
    """Type alias - actual implementation in elara.sessions.session.SessionMessage"""
    pass