"""Authenticated owner-scoped browser conversation endpoints."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from elara.api.auth_routes import get_current_user
from elara.chat.repository import ConversationStore

_store = ConversationStore()


def _owner(request: Request) -> str:
    # Guests may use their own persistent conversation namespace. The
    # authenticated subject (including the unique guest ID) remains the owner key.
    claims = get_current_user(request)
    subject = claims.get("sub") if isinstance(claims, dict) else None
    if not isinstance(subject, str) or not subject.strip():
        raise HTTPException(status_code=401, detail="Invalid authenticated identity")
    return subject


class CreateConversationRequest(BaseModel):
    title: str = Field(default="New conversation", max_length=120)


def register_routes(app: FastAPI) -> None:
    @app.get("/v1/conversations")
    def list_conversations(request: Request) -> dict:
        return {"conversations": _store.list_for_owner(_owner(request))}

    @app.post("/v1/conversations", status_code=201)
    def create_conversation(body: CreateConversationRequest, request: Request) -> dict:
        return {"conversation": _store.create(_owner(request), body.title)}

    @app.get("/v1/conversations/{conversation_id}/messages")
    def list_conversation_messages(conversation_id: str, request: Request) -> dict:
        messages = _store.list_messages(_owner(request), conversation_id)
        if messages is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {"conversation_id": conversation_id, "messages": messages}

    @app.delete("/v1/conversations/{conversation_id}", status_code=204)
    def delete_conversation(conversation_id: str, request: Request) -> None:
        if not _store.delete(_owner(request), conversation_id):
            raise HTTPException(status_code=404, detail="Conversation not found")
        return None
