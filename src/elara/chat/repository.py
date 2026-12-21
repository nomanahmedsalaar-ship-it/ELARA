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

    def owner_inventory(self, owner_id: str) -> dict:
        """Return counts and UTF-8 payload size for one owner's chat data only."""
        owner_id = self._require_owner(owner_id)
        with self._connect() as conn:
            conn.execute("BEGIN")
            conversation_count = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()[0]
            message_stats = conn.execute(
                """SELECT COUNT(*), COALESCE(SUM(
                       length(CAST(role AS BLOB)) +
                       length(CAST(content AS BLOB)) +
                       length(CAST(created_at AS BLOB))
                   ), 0)
                   FROM conversation_messages WHERE owner_id = ?""",
                (owner_id,),
            ).fetchone()
            conversation_bytes = conn.execute(
                """SELECT COALESCE(SUM(
                       length(CAST(id AS BLOB)) +
                       length(CAST(title AS BLOB)) +
                       length(CAST(created_at AS BLOB)) +
                       length(CAST(updated_at AS BLOB))
                   ), 0)
                   FROM conversations WHERE owner_id = ?""",
                (owner_id,),
            ).fetchone()[0]
        return {
            "conversations": int(conversation_count),
            "messages": int(message_stats[0]),
            "chat_bytes": int(conversation_bytes + message_stats[1]),
        }

    def export_owner_backup(self, owner_id: str) -> dict:
        """Export every conversation and message owned by one authenticated identity."""
        owner_id = self._require_owner(owner_id)
        with self._connect() as conn:
            # Keep parent rows and their message snapshots consistent while
            # concurrent chat requests continue writing to the WAL database.
            conn.execute("BEGIN")
            conversations = conn.execute(
                """SELECT id, title, created_at, updated_at
                   FROM conversations WHERE owner_id = ?
                   ORDER BY created_at, id""",
                (owner_id,),
            ).fetchall()
            result = []
            for conversation in conversations:
                messages = conn.execute(
                    """SELECT role, content, created_at FROM conversation_messages
                       WHERE conversation_id = ? AND owner_id = ? ORDER BY id""",
                    (conversation["id"], owner_id),
                ).fetchall()
                result.append({
                    "id": conversation["id"],
                    "title": conversation["title"],
                    "created_at": conversation["created_at"],
                    "updated_at": conversation["updated_at"],
                    "messages": [dict(message) for message in messages],
                })
        return {"version": 1, "conversations": result}

    def restore_owner_backup(self, owner_id: str, payload: dict) -> dict:
        """Atomically import an account's conversations without touching other owners."""
        owner_id = self._require_owner(owner_id)
        if not isinstance(payload, dict) or payload.get("version") != 1:
            raise ValueError("Unsupported chat backup format")
        conversations = payload.get("conversations")
        if not isinstance(conversations, list) or len(conversations) > 20_000:
            raise ValueError("Invalid chat backup conversation list")
        prepared = []
        seen_ids = set()
        total_messages = 0
        for item in conversations:
            if not isinstance(item, dict):
                raise ValueError("Invalid chat backup conversation")
            conversation_id = item.get("id")
            title = item.get("title")
            created_at = item.get("created_at")
            updated_at = item.get("updated_at")
            messages = item.get("messages")
            if (
                not isinstance(conversation_id, str) or not conversation_id
                or len(conversation_id) > 64 or conversation_id in seen_ids
                or not isinstance(title, str) or not title or len(title) > 120
                or not isinstance(created_at, str) or not created_at or len(created_at) > 64
                or not isinstance(updated_at, str) or not updated_at or len(updated_at) > 64
                or not isinstance(messages, list)
            ):
                raise ValueError("Invalid chat backup conversation fields")
            seen_ids.add(conversation_id)
            total_messages += len(messages)
            if total_messages > 200_000:
                raise ValueError("Chat backup contains too many messages")
            safe_messages = []
            for message in messages:
                if not isinstance(message, dict):
                    raise ValueError("Invalid chat backup message")
                role = message.get("role")
                content = message.get("content")
                timestamp = message.get("created_at")
                if (
                    role not in {"user", "assistant"}
                    or not isinstance(content, str) or not content.strip()
                    or len(content) > MAX_MESSAGE_CHARS
                    or not isinstance(timestamp, str) or not timestamp or len(timestamp) > 64
                ):
                    raise ValueError("Invalid chat backup message fields")
                safe_messages.append((role, content, timestamp))
            prepared.append((conversation_id, title, created_at, updated_at, safe_messages))

        inserted_messages = 0
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for conversation_id, title, created_at, updated_at, messages in prepared:
                collision = conn.execute(
                    "SELECT owner_id FROM conversations WHERE id = ?",
                    (conversation_id,),
                ).fetchone()
                if collision is not None:
                    conn.rollback()
                    raise ValueError("Chat backup conversation ID already exists")
                conn.execute(
                    """INSERT INTO conversations (id, owner_id, title, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (conversation_id, owner_id, title, created_at, updated_at),
                )
                for role, content, timestamp in messages:
                    conn.execute(
                        """INSERT INTO conversation_messages
                           (conversation_id, owner_id, role, content, created_at)
                           VALUES (?, ?, ?, ?, ?)""",
                        (conversation_id, owner_id, role, content, timestamp),
                    )
                    inserted_messages += 1
            conn.commit()
        return {"conversations": len(prepared), "messages": inserted_messages}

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
