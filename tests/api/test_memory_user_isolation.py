from __future__ import annotations

from fastapi.testclient import TestClient

from elara.api import memory_routes
from elara.api.auth_routes import _create_access_token
from elara.api.server import app


def test_memory_workspaces_are_separate_per_authenticated_account(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    memory_routes._layered_memories.clear()

    alice = memory_routes.get_memory("alice@example.test")
    bob = memory_routes.get_memory("bob@example.test")

    alice.add_to_working("user", "Alice private note")
    bob.add_to_working("user", "Bob private note")

    assert alice is not bob
    assert [entry.content for entry in alice.working.get_entries()] == [
        "Alice private note"
    ]
    assert [entry.content for entry in bob.working.get_entries()] == [
        "Bob private note"
    ]
    assert alice.store.path != bob.store.path
    assert str(alice.store.path).startswith(str(tmp_path))
    assert str(bob.store.path).startswith(str(tmp_path))


def test_memory_api_rejects_missing_authentication():
    client = TestClient(app)
    response = client.get("/v1/memory/working")
    assert response.status_code == 401


def test_memory_api_uses_jwt_subject_for_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "memory-isolation-test-secret")
    memory_routes._layered_memories.clear()

    alice_memory = memory_routes.get_memory("alice@example.test")
    alice_memory.add_to_working("user", "Alice API-only content")

    token = _create_access_token("alice@example.test", "reader")
    client = TestClient(app)
    response = client.get(
        "/v1/memory/working",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["entries"][0]["content"] == "Alice API-only content"
