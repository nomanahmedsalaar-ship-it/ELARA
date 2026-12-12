"""Authenticated conversation API ownership tests."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api import chat_routes
from elara.chat.repository import ConversationStore


def test_conversation_api_scopes_every_operation_to_authenticated_subject(tmp_path, monkeypatch):
    app = FastAPI()
    monkeypatch.setattr(chat_routes, "_store", ConversationStore(tmp_path / "api.db"))

    def fake_current_user(request):
        token = request.headers.get("Authorization", "")
        if token == "Bearer user-a":
            return {"sub": "user-a", "role": "reader"}
        if token == "Bearer user-b":
            return {"sub": "user-b", "role": "reader"}
        from fastapi import HTTPException
        raise HTTPException(status_code=401)

    monkeypatch.setattr(chat_routes, "get_current_user", fake_current_user)
    chat_routes.register_routes(app)
    client = TestClient(app)

    created = client.post(
        "/v1/conversations",
        headers={"Authorization": "Bearer user-a"},
        json={"title": "A private conversation"},
    )
    assert created.status_code == 201
    conversation_id = created.json()["conversation"]["id"]

    assert client.get(
        "/v1/conversations",
        headers={"Authorization": "Bearer user-a"},
    ).json()["conversations"][0]["id"] == conversation_id

    assert client.get(
        f"/v1/conversations/{conversation_id}/messages",
        headers={"Authorization": "Bearer user-b"},
    ).status_code == 404
    assert client.delete(
        f"/v1/conversations/{conversation_id}",
        headers={"Authorization": "Bearer user-b"},
    ).status_code == 404
    assert client.get(
        "/v1/conversations",
        headers={"Authorization": "Bearer user-b"},
    ).json()["conversations"] == []

    assert client.delete(
        f"/v1/conversations/{conversation_id}",
        headers={"Authorization": "Bearer user-a"},
    ).status_code == 204


def test_conversation_api_requires_authentication(tmp_path, monkeypatch):
    app = FastAPI()
    monkeypatch.setattr(chat_routes, "_store", ConversationStore(tmp_path / "auth.db"))

    def reject(_request):
        from fastapi import HTTPException
        raise HTTPException(status_code=401)

    monkeypatch.setattr(chat_routes, "get_current_user", reject)
    chat_routes.register_routes(app)
    response = TestClient(app).get("/v1/conversations")
    assert response.status_code == 401


def test_conversation_api_rejects_missing_subject(tmp_path, monkeypatch):
    from fastapi import HTTPException

    app = FastAPI()
    monkeypatch.setattr(chat_routes, "_store", ConversationStore(tmp_path / "bad-sub.db"))
    monkeypatch.setattr(chat_routes, "get_current_user", lambda _request: {"role": "reader"})
    chat_routes.register_routes(app)
    response = TestClient(app).get("/v1/conversations")
    assert response.status_code == 401


def test_guest_can_access_only_its_own_persistent_conversations(tmp_path, monkeypatch):
    app = FastAPI()
    monkeypatch.setattr(chat_routes, "_store", ConversationStore(tmp_path / "guest.db"))

    def fake_current_user(request):
        token = request.headers.get("Authorization", "")
        if token == "Bearer guest-a":
            return {"sub": "guest-a-id", "role": "reader", "identity_type": "guest"}
        if token == "Bearer guest-b":
            return {"sub": "guest-b-id", "role": "reader", "identity_type": "guest"}
        from fastapi import HTTPException
        raise HTTPException(status_code=401)

    monkeypatch.setattr(chat_routes, "get_current_user", fake_current_user)
    chat_routes.register_routes(app)
    client = TestClient(app)

    created = client.post(
        "/v1/conversations",
        headers={"Authorization": "Bearer guest-a"},
        json={"title": "Guest's saved chat"},
    )
    assert created.status_code == 201
    conversation_id = created.json()["conversation"]["id"]

    assert client.get(
        "/v1/conversations",
        headers={"Authorization": "Bearer guest-a"},
    ).json()["conversations"][0]["id"] == conversation_id
    assert client.get(
        "/v1/conversations",
        headers={"Authorization": "Bearer guest-b"},
    ).json()["conversations"] == []
    assert client.get(
        f"/v1/conversations/{conversation_id}/messages",
        headers={"Authorization": "Bearer guest-b"},
    ).status_code == 404
