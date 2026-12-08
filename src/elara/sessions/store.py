"""SessionStore — SQLite + FTS5 persistence for sessions."""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from elara.paths import get_data_dir
from elara.sessions.session import Session, SessionState

logger = logging.getLogger("elara.sessions.store")


class SessionStore:
    """SQLite-backed session repository with FTS5 full-text search."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_data_dir() / "sessions.db"
        if db_path is None:
            from elara.data_migration import migrate_legacy_database_candidates

            migrate_legacy_database_candidates(
                self.db_path,
                (
                    Path.cwd() / "data" / "sessions.db",
                    Path(__file__).resolve().parents[3] / "data" / "sessions.db",
                ),
            )
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")

            # Main sessions table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    state TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    ended_at TEXT,
                    summary TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '[]',
                    metadata TEXT NOT NULL DEFAULT '{}'
                )
                """
            )

            # Messages table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_messages (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
                """
            )

            # Turns table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_turns (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    user_message_id TEXT,
                    assistant_message_id TEXT,
                    tool_message_ids TEXT NOT NULL DEFAULT '[]',
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
                """
            )

            # FTS5 virtual table for full-text search on messages
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS session_messages_fts
                USING fts5(
                    session_id UNINDEXED,
                    message_id UNINDEXED,
                    role UNINDEXED,
                    content,
                    timestamp UNINDEXED,
                    content='session_messages',
                    content_rowid='rowid'
                )
                """
            )

            # Triggers to keep FTS in sync
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS session_messages_ai
                AFTER INSERT ON session_messages BEGIN
                    INSERT INTO session_messages_fts (rowid, session_id, message_id, role, content, timestamp)
                    VALUES (new.rowid, new.session_id, new.id, new.role, new.content, new.timestamp);
                END
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS session_messages_ad
                AFTER DELETE ON session_messages BEGIN
                    INSERT INTO session_messages_fts (session_messages_fts, rowid, session_id, message_id, role, content, timestamp)
                    VALUES ('delete', old.rowid, old.session_id, old.id, old.role, old.content, old.timestamp);
                END
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS session_messages_au
                AFTER UPDATE ON session_messages BEGIN
                    INSERT INTO session_messages_fts (session_messages_fts, rowid, session_id, message_id, role, content, timestamp)
                    VALUES ('delete', old.rowid, old.session_id, old.id, old.role, old.content, old.timestamp);
                    INSERT INTO session_messages_fts (rowid, session_id, message_id, role, content, timestamp)
                    VALUES (new.rowid, new.session_id, new.id, new.role, new.content, new.timestamp);
                END
                """
            )

            # Indexes
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_state ON sessions(state)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_updated ON sessions(updated_at)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_session ON session_messages(session_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_turns_session ON session_turns(session_id)"
            )

            conn.commit()

    # ---------------------------------------------------------------------
    # Session CRUD
    # ---------------------------------------------------------------------

    def create(self, session: Session) -> Session:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (id, title, state, created_at, updated_at, ended_at, summary, tags, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.id,
                    session.title,
                    session.state.value,
                    session.created_at.isoformat(),
                    session.updated_at.isoformat(),
                    session.ended_at.isoformat() if session.ended_at else None,
                    session.summary,
                    json.dumps(session.tags),
                    json.dumps(session.metadata),
                ),
            )
            conn.commit()
        return session

    def get(self, session_id: str) -> Session | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if not row:
                return None

            # Load messages
            msg_rows = conn.execute(
                "SELECT * FROM session_messages WHERE session_id = ? ORDER BY timestamp",
                (session_id,),
            ).fetchall()

            messages = []
            for m in msg_rows:
                messages.append(
                    {
                        "id": m["id"],
                        "role": m["role"],
                        "content": m["content"],
                        "timestamp": m["timestamp"],
                        "metadata": json.loads(m["metadata"]),
                    }
                )

            # Load turns
            turn_rows = conn.execute(
                "SELECT * FROM session_turns WHERE session_id = ? ORDER BY started_at",
                (session_id,),
            ).fetchall()

            turns = []
            for t in turn_rows:
                turns.append(
                    {
                        "id": t["id"],
                        "user_message_id": t["user_message_id"],
                        "assistant_message_id": t["assistant_message_id"],
                        "tool_message_ids": json.loads(t["tool_message_ids"]),
                        "started_at": t["started_at"],
                        "completed_at": t["completed_at"],
                    }
                )

            data = {
                "id": row["id"],
                "title": row["title"],
                "state": row["state"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "ended_at": row["ended_at"],
                "summary": row["summary"],
                "tags": json.loads(row["tags"]),
                "metadata": json.loads(row["metadata"]),
                "messages": messages,
                "turns": turns,
            }
            return Session.from_dict(data)

    def update(self, session: Session) -> Session:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET title = ?, state = ?, updated_at = ?, ended_at = ?, summary = ?, tags = ?, metadata = ?
                WHERE id = ?
                """,
                (
                    session.title,
                    session.state.value,
                    session.updated_at.isoformat(),
                    session.ended_at.isoformat() if session.ended_at else None,
                    session.summary,
                    json.dumps(session.tags),
                    json.dumps(session.metadata),
                    session.id,
                ),
            )
            conn.commit()
        return session

    def delete(self, session_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            conn.commit()
            return cursor.rowcount > 0

    def list(
        self,
        state: SessionState | None = None,
        limit: int = 100,
        offset: int = 0,
        order_by: str = "updated_at",
        order_desc: bool = True,
    ) -> list[Session]:
        valid_order = {"created_at", "updated_at", "title"}
        if order_by not in valid_order:
            order_by = "updated_at"

        order = "DESC" if order_desc else "ASC"
        where = "WHERE state = ?" if state else ""
        params = [state.value] if state else []
        params.extend([limit, offset])

        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT id FROM sessions {where} ORDER BY {order_by} {order} LIMIT ? OFFSET ?",
                params,
            ).fetchall()

        sessions = []
        for row in rows:
            session = self.get(row["id"])
            if session:
                sessions.append(session)
        return sessions

    def count(self, state: SessionState | None = None) -> int:
        where = "WHERE state = ?" if state else ""
        params = [state.value] if state else []
        with self._connect() as conn:
            row = conn.execute(f"SELECT COUNT(*) as c FROM sessions {where}", params).fetchone()
            return row["c"]

    # ---------------------------------------------------------------------
    # Message operations
    # ---------------------------------------------------------------------

    def add_message(self, session_id: str, message: Any) -> None:
        """Add a single message (dict with id, role, content, timestamp, metadata)."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO session_messages (id, session_id, role, content, timestamp, metadata)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    message["id"],
                    session_id,
                    message["role"],
                    message["content"],
                    message["timestamp"],
                    json.dumps(message["metadata"]),
                ),
            )
            conn.commit()

    def add_turn(self, session_id: str, turn: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO session_turns (id, session_id, user_message_id, assistant_message_id, tool_message_ids, started_at, completed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    turn["id"],
                    session_id,
                    turn.get("user_message_id"),
                    turn.get("assistant_message_id"),
                    json.dumps(turn.get("tool_message_ids", [])),
                    turn["started_at"],
                    turn.get("completed_at"),
                ),
            )
            conn.commit()

    def update_turn(self, session_id: str, turn: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE session_turns
                SET assistant_message_id = ?, tool_message_ids = ?, completed_at = ?
                WHERE id = ? AND session_id = ?
                """,
                (
                    turn.get("assistant_message_id"),
                    json.dumps(turn.get("tool_message_ids", [])),
                    turn.get("completed_at"),
                    turn["id"],
                    session_id,
                ),
            )
            conn.commit()

    # ---------------------------------------------------------------------
    # Full-text search
    # ---------------------------------------------------------------------

    def search(
        self, query: str, session_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Full-text search across session messages."""
        # FTS5 MATCH requires at least one token; empty/whitespace-only queries
        # are rejected here so they never reach the SQL MATCH clause.
        query = query.strip()
        if not query:
            return []

        sql = """
            SELECT m.session_id, m.id as message_id, m.role, m.content, m.timestamp, m.metadata,
                   s.title, s.state
            FROM session_messages_fts fts
            JOIN session_messages m ON m.rowid = fts.rowid
            JOIN sessions s ON s.id = m.session_id
            WHERE session_messages_fts MATCH ?
        """
        params: list[str] = [query]
        if session_id:
            sql += " AND m.session_id = ?"
            params.append(session_id)
        sql += " ORDER BY m.timestamp DESC LIMIT ?"
        params.append(str(limit))

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            {
                "session_id": r["session_id"],
                "message_id": r["message_id"],
                "role": r["role"],
                "content": r["content"],
                "timestamp": r["timestamp"],
                "metadata": json.loads(r["metadata"]),
                "session_title": r["title"],
                "session_state": r["state"],
            }
            for r in rows
        ]

    def search_sessions(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Search sessions by content, return session summaries with match snippets."""
        # FTS5 MATCH requires at least one token; empty/whitespace-only queries
        # are rejected here so they never reach the SQL MATCH clause.
        query = query.strip()
        if not query:
            return []

        # Use subquery to find matching sessions, then fetch details
        sql = """
            SELECT DISTINCT s.id, s.title, s.state, s.created_at, s.updated_at, s.summary
            FROM sessions s
            WHERE s.id IN (
                SELECT DISTINCT m.session_id
                FROM session_messages_fts fts
                JOIN session_messages m ON m.rowid = fts.rowid
                WHERE session_messages_fts MATCH ?
            )
            ORDER BY s.updated_at DESC
            LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(sql, [query, limit]).fetchall()

        return [
            {
                "id": r["id"],
                "title": r["title"],
                "state": r["state"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
                "summary": r["summary"],
                "snippet": "",
            }
            for r in rows
        ]

    # ---------------------------------------------------------------------
    # Resume support
    # ---------------------------------------------------------------------

    def get_recent_active(self, limit: int = 10) -> list[Session]:
        """Get recently active sessions for resume UI."""
        return self.list(state=SessionState.ACTIVE, limit=limit, order_by="updated_at", order_desc=True)

    def get_recent_paused(self, limit: int = 10) -> list[Session]:
        return self.list(state=SessionState.PAUSED, limit=limit, order_by="updated_at", order_desc=True)

    def get_archived(self, limit: int = 50) -> list[Session]:
        return self.list(state=SessionState.ARCHIVED, limit=limit, order_by="updated_at", order_desc=True)