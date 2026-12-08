"""Security and persistence tests for authenticated conversations."""

from __future__ import annotations

from elara.chat.repository import ConversationStore


def test_conversations_are_isolated_between_owners(tmp_path):
    store = ConversationStore(tmp_path / "chat.db")
    a = store.create("user-a", "A private chat")
    b = store.create("user-b", "B private chat")

    assert [item["id"] for item in store.list_for_owner("user-a")] == [a["id"]]
    assert [item["id"] for item in store.list_for_owner("user-b")] == [b["id"]]
    assert store.get("user-b", a["id"]) is None
    assert store.list_messages("user-b", a["id"]) is None
    assert store.append_message("user-b", a["id"], "user", "intrusion") is None
    assert not store.delete("user-b", a["id"])
    assert store.get("user-a", a["id"]) is not None


def test_messages_survive_store_restart_and_keep_order(tmp_path):
    path = tmp_path / "chat.db"
    first = ConversationStore(path)
    conversation = first.create("user-a")
    first.append_message("user-a", conversation["id"], "user", "hello")
    first.append_message("user-a", conversation["id"], "assistant", "hi")

    reopened = ConversationStore(path)
    messages = reopened.list_messages("user-a", conversation["id"])
    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "hello"), ("assistant", "hi")
    ]


def test_owner_is_not_mutable_through_store_operations(tmp_path):
    store = ConversationStore(tmp_path / "chat.db")
    conversation = store.create("user-a")
    store.append_message("user-a", conversation["id"], "user", "owned")
    assert store.get("user-b", conversation["id"]) is None
    assert store.list_for_owner("user-b") == []


def test_delete_cascades_messages(tmp_path):
    store = ConversationStore(tmp_path / "chat.db")
    conversation = store.create("user-a")
    store.append_message("user-a", conversation["id"], "user", "hello")
    assert store.delete("user-a", conversation["id"])
    assert store.get("user-a", conversation["id"]) is None
    assert store.list_messages("user-a", conversation["id"]) is None


def test_rejects_invalid_roles_empty_and_oversized_messages(tmp_path):
    import pytest
    from elara.chat.repository import MAX_MESSAGE_CHARS

    store = ConversationStore(tmp_path / "chat.db")
    conversation = store.create("user-a")
    with pytest.raises(ValueError):
        store.append_message("user-a", conversation["id"], "system", "override")
    with pytest.raises(ValueError):
        store.append_message("user-a", conversation["id"], "user", "  ")
    with pytest.raises(ValueError):
        store.append_message("user-a", conversation["id"], "user", "x" * (MAX_MESSAGE_CHARS + 1))


def test_requires_nonempty_owner(tmp_path):
    import pytest

    store = ConversationStore(tmp_path / "chat.db")
    with pytest.raises(ValueError):
        store.create(" ")
