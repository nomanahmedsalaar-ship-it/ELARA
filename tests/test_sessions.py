"""Tests for Session Manager (Phase 6)."""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from elara.sessions.manager import SessionManager, SessionSummary, get_session_manager, set_session_manager
from elara.sessions.session import Session, SessionMessage, SessionState, SessionTurn
from elara.sessions.store import SessionStore
from elara.tools.skills import SessionManageTool, SessionSearchTool


# -------------------------------------------------------------------------
# Fixtures
# -------------------------------------------------------------------------

@pytest.fixture
def temp_db():
    with tempfile.TemporaryDirectory() as tmp:
        yield Path(tmp) / "sessions.db"


@pytest.fixture
def store(temp_db):
    return SessionStore(db_path=temp_db)


@pytest.fixture
def manager(store):
    mgr = SessionManager(store=store)
    set_session_manager(mgr)
    return mgr


# -------------------------------------------------------------------------
# Session Model Tests
# -------------------------------------------------------------------------

class TestSessionModel:
    def test_session_creation(self):
        session = Session(title="Test Session")
        assert session.title == "Test Session"
        assert session.state == SessionState.ACTIVE
        assert session.message_count == 0
        assert session.turn_count == 0
        assert session.is_active

    def test_add_message(self):
        session = Session()
        msg = session.add_message("user", "Hello")
        assert msg.role == "user"
        assert msg.content == "Hello"
        assert session.message_count == 1

    def test_start_turn(self):
        session = Session()
        turn = session.start_turn("User message")
        assert turn.user_message is not None
        assert turn.user_message.content == "User message"
        assert session.turn_count == 1

    def test_complete_turn(self):
        session = Session()
        turn = session.start_turn("Question")
        completed = session.complete_turn(turn.id, "Answer")
        assert completed is not None
        assert completed.assistant_message is not None
        assert completed.assistant_message.content == "Answer"
        assert completed.completed_at is not None

    def test_session_state_transitions(self):
        session = Session()
        assert session.state == SessionState.ACTIVE

        session.pause()
        assert session.state == SessionState.PAUSED

        session.resume()
        assert session.state == SessionState.ACTIVE

        session.end()
        assert session.state == SessionState.ENDED
        assert session.ended_at is not None

        session.resume()  # Can resume from ended
        assert session.state == SessionState.ACTIVE

        session.archive()
        assert session.state == SessionState.ARCHIVED

    def test_to_dict_from_dict(self):
        session = Session(title="Roundtrip Test")
        session.add_message("user", "Hello")
        session.add_message("assistant", "Hi there")

        data = session.to_dict()
        restored = Session.from_dict(data)

        assert restored.id == session.id
        assert restored.title == session.title
        assert restored.message_count == session.message_count
        assert restored.messages[0].content == "Hello"
        assert restored.messages[1].content == "Hi there"


# -------------------------------------------------------------------------
# SessionStore Tests
# -------------------------------------------------------------------------

class TestSessionStore:
    def test_create_and_get(self, store):
        session = Session(title="Test")
        store.create(session)

        retrieved = store.get(session.id)
        assert retrieved is not None
        assert retrieved.title == "Test"

    def test_update_session(self, store):
        session = Session(title="Original")
        store.create(session)

        session.title = "Updated"
        session.update_summary("Test summary")
        store.update(session)

        retrieved = store.get(session.id)
        assert retrieved.title == "Updated"
        assert retrieved.summary == "Test summary"

    def test_delete_session(self, store):
        session = Session(title="To Delete")
        store.create(session)

        success = store.delete(session.id)
        assert success
        assert store.get(session.id) is None

    def test_list_sessions(self, store):
        for i in range(5):
            session = Session(title=f"Session {i}")
            store.create(session)

        sessions = store.list(limit=3)
        assert len(sessions) == 3

    def test_search_messages(self, store):
        session = Session(title="Search Test")
        store.create(session)
        session.add_message("user", "Python programming is fun")
        session.add_message("assistant", "Yes, Python is great")
        store.add_message(session.id, {
            "id": session.messages[0].id,
            "role": "user",
            "content": session.messages[0].content,
            "timestamp": session.messages[0].timestamp.isoformat(),
            "metadata": {},
        })
        store.add_message(session.id, {
            "id": session.messages[1].id,
            "role": "assistant",
            "content": session.messages[1].content,
            "timestamp": session.messages[1].timestamp.isoformat(),
            "metadata": {},
        })

        results = store.search("Python", session_id=session.id)
        assert len(results) > 0
        assert any("Python" in r["content"] for r in results)

    def test_search_sessions(self, store):
        session = Session(title="Python Session")
        store.create(session)
        session.add_message("user", "Learning Python")
        store.add_message(session.id, {
            "id": session.messages[0].id,
            "role": "user",
            "content": session.messages[0].content,
            "timestamp": session.messages[0].timestamp.isoformat(),
            "metadata": {},
        })

        results = store.search_sessions("Python")
        assert len(results) > 0
        assert results[0]["title"] == "Python Session"


# -------------------------------------------------------------------------
# SessionManager Tests
# -------------------------------------------------------------------------

class TestSessionManager:
    def test_create_session(self, manager):
        session = manager.create_session(title="New Session")
        assert session.title == "New Session"
        assert session.is_active

        # Verify persisted
        retrieved = manager.get_session(session.id)
        assert retrieved is not None
        assert retrieved.title == "New Session"

    def test_get_current_session(self, manager):
        session = manager.create_session(title="Current Test")
        current = manager.get_current()
        assert current is not None
        assert current.id == session.id

    def test_resume_session(self, manager):
        session = manager.create_session(title="Resume Test")
        manager.pause_session(session.id)

        resumed = manager.resume_session(session.id)
        assert resumed.state == SessionState.ACTIVE

    def test_pause_and_end_session(self, manager):
        session = manager.create_session(title="Lifecycle Test")

        paused = manager.pause_session(session.id)
        assert paused.state == SessionState.PAUSED

        ended = manager.end_session(session.id)
        assert ended.state == SessionState.ENDED

    def test_archive_session(self, manager):
        session = manager.create_session(title="Archive Test")
        archived = manager.archive_session(session.id)
        assert archived.state == SessionState.ARCHIVED

    def test_delete_session(self, manager):
        session = manager.create_session(title="Delete Test")
        success = manager.delete_session(session.id)
        assert success
        assert manager.get_session(session.id) is None

    def test_add_messages(self, manager):
        session = manager.create_session(title="Messages Test")

        user_msg = manager.add_user_message(session.id, "Hello")
        assert user_msg.role == "user"

        assistant_msg = manager.add_assistant_message(session.id, "Hi")
        assert assistant_msg.role == "assistant"

        tool_msg = manager.add_tool_message(session.id, "Tool result")
        assert tool_msg.role == "tool"

    def test_turn_lifecycle(self, manager):
        session = manager.create_session(title="Turn Test")

        turn = manager.start_turn(session.id, "Question")
        assert turn.user_message is not None

        completed = manager.complete_turn(session.id, turn.id, "Answer")
        assert completed is not None
        assert completed.assistant_message is not None

    def test_list_sessions(self, manager):
        for i in range(5):
            manager.create_session(title=f"Session {i}")

        summaries = manager.list_sessions(limit=3)
        assert len(summaries) == 3
        assert all(isinstance(s, SessionSummary) for s in summaries)

    def test_search_messages(self, manager):
        session = manager.create_session(title="Search Test")
        manager.add_user_message(session.id, "Python programming")
        manager.add_assistant_message(session.id, "Python is great")

        results = manager.search_messages("Python", session_id=session.id)
        assert len(results) > 0

    def test_search_sessions(self, manager):
        session = manager.create_session(title="Python Session")
        manager.add_user_message(session.id, "Learning Python")

        results = manager.search_sessions("Python")
        assert len(results) > 0
        assert results[0]["title"] == "Python Session"


# -------------------------------------------------------------------------
# Tool Tests
# -------------------------------------------------------------------------

class TestSessionTools:
    def test_session_manage_create(self, manager):
        tool = SessionManageTool()
        result = tool.execute(action="create", title="Tool Created")
        assert result.success
        data = json.loads(result.output)
        assert "session_id" in data

    def test_session_manage_current(self, manager):
        manager.create_session(title="Current Test")

        tool = SessionManageTool()
        result = tool.execute(action="current")
        assert result.success
        data = json.loads(result.output)
        assert data["title"] == "Current Test"

    def test_session_manage_lifecycle(self, manager):
        session = manager.create_session(title="Lifecycle Test")
        tool = SessionManageTool()

        # Pause
        result = tool.execute(action="pause", session_id=session.id)
        assert result.success

        # Resume
        result = tool.execute(action="resume", session_id=session.id)
        assert result.success

        # End
        result = tool.execute(action="end", session_id=session.id)
        assert result.success

    def test_session_search_list(self, manager):
        manager.create_session(title="Search Test 1")
        manager.create_session(title="Search Test 2")

        tool = SessionSearchTool()
        result = tool.execute(mode="list", limit=10)
        assert result.success
        data = json.loads(result.output)
        assert len(data) >= 2

    def test_session_search_query(self, manager):
        session = manager.create_session(title="Python Test")
        manager.add_user_message(session.id, "Python programming question")

        tool = SessionSearchTool()
        result = tool.execute(query="Python", mode="messages")
        assert result.success
        data = json.loads(result.output)
        assert len(data) > 0


# -------------------------------------------------------------------------
# Integration Tests
# -------------------------------------------------------------------------

class TestSessionIntegration:
    def test_full_conversation_flow(self, manager):
        # Create session
        session = manager.create_session(title="Integration Test")

        # Multiple turns
        for i in range(3):
            turn = manager.start_turn(session.id, f"Question {i}")
            manager.complete_turn(session.id, turn.id, f"Answer {i}")
            manager.add_tool_message(session.id, f"Tool result {i}")

        # Verify
        retrieved = manager.get_session(session.id)
        assert retrieved.message_count == 9  # 3 user + 3 assistant + 3 tool
        assert retrieved.turn_count == 3

        # Search
        results = manager.search_messages("Question", session_id=session.id)
        assert len(results) == 3

        # End session
        manager.end_session(session.id)
        # Re-fetch to get updated state
        retrieved = manager.get_session(session.id)
        assert retrieved.state == SessionState.ENDED

    def test_session_resume_after_restart(self, temp_db):
        # Simulate "restart" by creating new manager with same DB
        store1 = SessionStore(db_path=temp_db)
        manager1 = SessionManager(store=store1)

        session = manager1.create_session(title="Persistent Session")
        manager1.add_user_message(session.id, "Hello")
        manager1.add_assistant_message(session.id, "Hi there")

        # "Restart"
        store2 = SessionStore(db_path=temp_db)
        manager2 = SessionManager(store=store2)

        # Retrieve
        retrieved = manager2.get_session(session.id)
        assert retrieved is not None
        assert retrieved.title == "Persistent Session"
        assert retrieved.message_count == 2
        # The new manager restores the most recently active persisted session.
        current = manager2.get_current()
        assert current is not None
        assert current.id == session.id
        assert current.message_count == 2

def test_session_store_defaults_to_platform_data_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "elara-data"))
    store = SessionStore()
    assert store.db_path == tmp_path / "elara-data" / "sessions.db"
