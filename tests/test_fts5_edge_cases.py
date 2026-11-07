"""Edge-case tests for SessionStore FTS5 search (empty-query crash)."""

from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from elara.sessions.session import Session
from elara.sessions.store import SessionStore


# -------------------------------------------------------------------------/
# Fixtures
# -------------------------------------------------------------------------/

@pytest.fixture
def temp_db():
    with tempfile.TemporaryDirectory() as tmp:
        yield Path(tmp) / "sessions.db"


@pytest.fixture
def store(temp_db):
    return SessionStore(db_path=temp_db)


@pytest.fixture
def sample_session(store):
    """Create a session with two messages to search against."""
    session = Session(title="Search Test")
    store.create(session)
    user_msg = session.add_message("user", "Python programming is fun")
    store.add_message(
        session.id,
        {
            "id": user_msg.id,
            "role": "user",
            "content": user_msg.content,
            "timestamp": user_msg.timestamp.isoformat(),
            "metadata": {},
        },
    )
    assistant_msg = session.add_message("assistant", "Python is great")
    store.add_message(
        session.id,
        {
            "id": assistant_msg.id,
            "role": "assistant",
            "content": assistant_msg.content,
            "timestamp": assistant_msg.timestamp.isoformat(),
            "metadata": {},
        },
    )
    return session


@pytest.fixture
def sample_store(store):
    """Create a session with two Python messages plus a data message, return the store."""
    session = Session(title="Search Test")
    store.create(session)
    user_msg = session.add_message("user", "Python programming is fun")
    store.add_message(
        session.id,
        {
            "id": user_msg.id,
            "role": "user",
            "content": user_msg.content,
            "timestamp": user_msg.timestamp.isoformat(),
            "metadata": {},
        },
    )
    assistant_msg = session.add_message("assistant", "Python is great")
    store.add_message(
        session.id,
        {
            "id": assistant_msg.id,
            "role": "assistant",
            "content": assistant_msg.content,
            "timestamp": assistant_msg.timestamp.isoformat(),
            "metadata": {},
        },
    )
    # Data message so prefix/boolean/phrase queries can be exercised.
    data_msg = session.add_message("user", "data-science and databases")
    store.add_message(
        session.id,
        {
            "id": data_msg.id,
            "role": "user",
            "content": data_msg.content,
            "timestamp": data_msg.timestamp.isoformat(),
            "metadata": {},
        },
    )
    return store


# -------------------------------------------------------------------------/
# Empty and whitespace-only queries
# -------------------------------------------------------------------------/

class TestSearchEmptyQuery:
    def test_empty_query_returns_empty_list(self, store):
        session = Session(title="Empty Query Test")
        store.create(session)

        results = store.search("")
        assert results == []

    def test_whitespace_query_returns_empty_list(self, store):
        session = Session(title="Whitespace Query Test")
        store.create(session)

        results = store.search("   \t\n  ")
        assert results == []

    def test_blank_query_returns_empty_list(self, store):
        session = Session(title="Blank Query Test")
        store.create(session)

        results = store.search("\u00a0")
        assert results == []


class TestSearchCursorControls:
    def test_empty_session_search_returns_empty_list(self, store):
        session = Session(title="Empty Session")
        store.create(session)

        results = store.search("Python")
        assert results == []


# -------------------------------------------------------------------------/
# Whitespace trimming still matches
# -------------------------------------------------------------------------/

class TestSearchWhitespace:
    def test_query_with_surrounding_whitespace_matches(self, sample_session, store):
        results = store.search("  Python  ", session_id=sample_session.id)
        assert len(results) > 0
        assert any("Python" in r["content"] for r in results)

    def test_query_with_leading_whitespace(self, sample_session, store):
        results = store.search("  Python", session_id=sample_session.id)
        assert len(results) > 0


# -------------------------------------------------------------------------/
# Special characters in queries
# -------------------------------------------------------------------------/

class TestSearchSpecialChars:
    def test_query_with_prefix_star(self, sample_store):
        # Prefix query (special char *): matches any word starting with "data".
        results = sample_store.search("data*")
        assert isinstance(results, list)
        assert any("data" in r["content"] for r in results)

    def test_query_with_quoted_phrase(self, sample_store):
        # Quoted phrase (special chars " ") must reach MATCH without raising.
        results = sample_store.search('"Python programming"')
        assert isinstance(results, list)
        assert any("Python programming" in r["content"] for r in results)

    def test_query_with_boolean_and(self, sample_store):
        # Boolean AND operator: both tokens must be present.
        results = sample_store.search("Python AND programming")
        assert isinstance(results, list)
        assert any("Python" in r["content"] and "programming" in r["content"] for r in results)
