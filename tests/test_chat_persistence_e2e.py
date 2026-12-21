"""End-to-end persistence checks for the authenticated browser chat API."""

from starlette.requests import Request

from elara.api import chat_routes, server
from elara.chat.repository import ConversationStore


def _request() -> Request:
    return Request({
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/chat",
        "raw_path": b"/chat",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
    })


def test_chat_history_survives_store_recreation_and_is_reused(tmp_path, monkeypatch):
    """A server restart/store rebuild must retain messages and feed them to chat."""
    database = tmp_path / "conversations.db"
    monkeypatch.setattr(chat_routes, "_store", ConversationStore(database))
    monkeypatch.setattr(
        server,
        "get_current_user",
        lambda _request: {"sub": "member@example.com", "role": "reader"},
    )

    observed_histories = []

    class FakeResponse:
        provider = "test-provider"

        def __init__(self, content):
            self.content = content

    class FakeCore:
        def process(self, message, task_type, **kwargs):
            observed_histories.append(kwargs["conversation_history"])
            return FakeResponse(f"reply to: {message}")

    monkeypatch.setattr(server, "get_user_core", lambda _user_id: FakeCore())

    class VerifiedProviderStore:
        def list_providers(self):
            return ["test-provider"]

        def get_provider(self, _name):
            return {"_elara_connection_verified": True}

    # Chat now fails closed until the admin has verified a central provider.
    monkeypatch.setattr(server, "_central_provider_store", VerifiedProviderStore())

    first = server.chat(
        server.ChatRequest(message="Remember this conversation"),
        _request(),
    )
    assert first.content == "reply to: Remember this conversation"
    assert first.conversation_id

    # Simulate process restart: discard the original store and reopen the same DB.
    monkeypatch.setattr(chat_routes, "_store", ConversationStore(database))
    second = server.chat(
        server.ChatRequest(
            message="What did I say?",
            conversation_id=first.conversation_id,
        ),
        _request(),
    )

    assert second.conversation_id == first.conversation_id
    assert observed_histories == [
        [],
        [
            ("user", "Remember this conversation"),
            ("assistant", "reply to: Remember this conversation"),
        ],
    ]
    messages = chat_routes._store.list_messages(
        "member@example.com", first.conversation_id
    )
    assert [(item["role"], item["content"]) for item in messages] == [
        ("user", "Remember this conversation"),
        ("assistant", "reply to: Remember this conversation"),
        ("user", "What did I say?"),
        ("assistant", "reply to: What did I say?"),
    ]


def test_chat_store_uses_persistent_data_dir_and_survives_reopen(tmp_path, monkeypatch):
    """The default store must persist under ELARA_DATA_DIR across store recreation."""
    data_dir = tmp_path / "elara-data"
    monkeypatch.setenv("ELARA_DATA_DIR", str(data_dir))

    first_store = ConversationStore()
    assert first_store.db_path == data_dir / "conversations.db"

    conversation = first_store.create("member@example.com", "Persistent chat")
    first_store.append_message(
        "member@example.com",
        conversation["id"],
        "user",
        "Keep this after restart",
    )

    reopened_store = ConversationStore()
    assert reopened_store.db_path == data_dir / "conversations.db"
    assert reopened_store.get("member@example.com", conversation["id"]) is not None
    messages = reopened_store.list_messages(
        "member@example.com", conversation["id"]
    )
    assert [(message["role"], message["content"]) for message in messages] == [
        ("user", "Keep this after restart")
    ]
