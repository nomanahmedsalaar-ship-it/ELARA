"""Owner-scoped persistent browser chat conversations."""

from __future__ import annotations

import os
import sqlite3
import stat
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from elara.paths import get_data_dir

MAX_MESSAGE_CHARS = 20_000
MAX_HISTORY_MESSAGES = 40


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConversationStore:
    """SQLite store whose public operations always require an authenticated owner."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        uses_default_data_dir = db_path is None
        self.db_path = Path(db_path) if db_path is not None else get_data_dir() / "conversations.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if uses_default_data_dir and os.name != "nt":
            if self.db_path.parent.is_symlink():
                raise RuntimeError("ELARA data directory cannot be a symlink for chat storage")
            os.chmod(self.db_path.parent, 0o700)
        self._prepare_database_file()
        self._init_schema()

    def _prepare_database_file(self) -> None:
        """Create the database without following a final-component symlink.

        On POSIX, the database contains private chat transcripts, so keep it
        owner-only even when the process umask is permissive or an older file
        was created with broader permissions.
        """
        if self.db_path.is_symlink():
            raise RuntimeError("Conversation database path cannot be a symlink")
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.db_path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise RuntimeError("Conversation database must be a regular, unlinked file")
            if os.name != "nt":
                os.fchmod(fd, 0o600)
        finally:
            os.close(fd)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_owner_updated
                    ON conversations(owner_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL
                        REFERENCES conversations(id) ON DELETE CASCADE,
                    owner_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conversation_messages_owner
                    ON conversation_messages(owner_id, conversation_id, id);
            """)

    @staticmethod
    def _require_owner(owner_id: str) -> str:
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("owner_id must be a non-empty authenticated identity")
        return owner_id

    def create(self, owner_id: str, title: str = "New conversation") -> dict:
        owner_id = self._require_owner(owner_id)
        now = _now()
        conversation_id = str(uuid.uuid4())
        safe_title = str(title).strip()[:120] or "New conversation"
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO conversations (id, owner_id, title, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (conversation_id, owner_id, safe_title, now, now),
            )
            conn.commit()
        return self.get(owner_id, conversation_id)

    def list_for_owner(self, owner_id: str, limit: int = 100, offset: int = 0) -> list[dict]:
        owner_id = self._require_owner(owner_id)
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, title, created_at, updated_at
                   FROM conversations WHERE owner_id = ?
                   ORDER BY updated_at DESC, id LIMIT ? OFFSET ?""",
                (owner_id, limit, offset),
            ).fetchall()
        return [dict(row) for row in rows]

    def get(self, owner_id: str, conversation_id: str) -> dict | None:
        owner_id = self._require_owner(owner_id)
        with self._connect() as conn:
            row = conn.execute(
                """SELECT id, title, created_at, updated_at FROM conversations
                   WHERE id = ? AND owner_id = ?""",
                (conversation_id, owner_id),
            ).fetchone()
        return dict(row) if row else None

    def list_messages(
        self, owner_id: str, conversation_id: str, limit: int = MAX_HISTORY_MESSAGES
    ) -> list[dict] | None:
        owner_id = self._require_owner(owner_id)
        limit = max(1, min(int(limit), MAX_HISTORY_MESSAGES))
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM conversations WHERE id = ? AND owner_id = ?",
                (conversation_id, owner_id),
            ).fetchone()
            if exists is None:
                return None
            rows = conn.execute(
                """SELECT id, role, content, created_at FROM conversation_messages
                   WHERE conversation_id = ? AND owner_id = ?
                   ORDER BY id DESC LIMIT ?""",
                (conversation_id, owner_id, limit),
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def append_message(
        self, owner_id: str, conversation_id: str, role: str, content: str
    ) -> dict | None:
        owner_id = self._require_owner(owner_id)
        if role not in {"user", "assistant"}:
            raise ValueError("role must be user or assistant")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("message content must be non-empty")
        if len(content) > MAX_MESSAGE_CHARS:
            raise ValueError(f"message exceeds {MAX_MESSAGE_CHARS} characters")
        now = _now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            owned = conn.execute(
                "SELECT 1 FROM conversations WHERE id = ? AND owner_id = ?",
                (conversation_id, owner_id),
            ).fetchone()
            if owned is None:
                conn.rollback()
                return None
            cursor = conn.execute(
                """INSERT INTO conversation_messages
                   (conversation_id, owner_id, role, content, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (conversation_id, owner_id, role, content, now),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ? AND owner_id = ?",
                (now, conversation_id, owner_id),
            )
            row = conn.execute(
                """SELECT id, role, content, created_at FROM conversation_messages
                   WHERE id = ? AND owner_id = ?""",
                (cursor.lastrowid, owner_id),
            ).fetchone()
            conn.commit()
        return dict(row)

    def delete(self, owner_id: str, conversation_id: str) -> bool:
        owner_id = self._require_owner(owner_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute(
                "DELETE FROM conversations WHERE id = ? AND owner_id = ?",
                (conversation_id, owner_id),
            )
            conn.commit()
        return result.rowcount > 0
