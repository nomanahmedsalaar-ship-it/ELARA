"""Security and persistence tests for authenticated conversations."""

from __future__ import annotations

import os
import stat

import pytest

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



@pytest.mark.skipif(os.name == "nt", reason="POSIX file mode bits are not enforced on Windows")
def test_database_file_is_created_and_restricted_to_owner(tmp_path):
    path = tmp_path / "chat.db"
    path.write_bytes(b"")
    path.chmod(0o644)

    ConversationStore(path)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink protections differ on Windows")
def test_database_path_rejects_symlink(tmp_path):
    target = tmp_path / "real.db"
    target.write_bytes(b"")
    link = tmp_path / "chat.db"
    link.symlink_to(target)

    with pytest.raises(RuntimeError, match="cannot be a symlink"):
        ConversationStore(link)

    assert target.read_bytes() == b""



@pytest.mark.skipif(os.name == "nt", reason="POSIX hard-link semantics differ on Windows")
def test_database_path_rejects_hard_link(tmp_path):
    target = tmp_path / "real.db"
    target.write_bytes(b"")
    linked = tmp_path / "chat.db"
    os.link(target, linked)

    with pytest.raises(RuntimeError, match="regular, unlinked file"):
        ConversationStore(linked)

    assert target.read_bytes() == b""



@pytest.mark.skipif(os.name == "nt", reason="POSIX directory mode bits are not enforced on Windows")
def test_default_chat_data_directory_is_private(tmp_path, monkeypatch):
    data_dir = tmp_path / "elara-data"
    data_dir.mkdir(mode=0o755)
    monkeypatch.setenv("ELARA_DATA_DIR", str(data_dir))

    ConversationStore()

    assert stat.S_IMODE(data_dir.stat().st_mode) == 0o700
