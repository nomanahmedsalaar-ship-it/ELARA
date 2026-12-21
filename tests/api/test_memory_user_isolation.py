from __future__ import annotations

from fastapi.testclient import TestClient

from elara.api import memory_routes, auth_routes
from elara.api import auth_routes

def _activate_test_user(email: str, role: str) -> None:
    auth_routes._get_or_create_google_user(email, email.split("@")[0])
    connection = auth_routes._connect_users_db()
    try:
        connection.execute(
            "UPDATE users SET role=?, account_status='approved' WHERE email=? COLLATE NOCASE",
            (role, email),
        )
        connection.commit()
    finally:
        connection.close()
    with auth_routes._users_lock:
        auth_routes._users[email]["role"] = role
        auth_routes._users[email]["account_status"] = "approved"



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
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("alice@example.test", "reader")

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

def test_user_approved_memory_and_consent_persist_per_account(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    memory_routes._layered_memories.clear()

    alice = memory_routes.get_memory("alice@example.test")
    alice.grant_consent(memory_routes.MemoryLayer.USER_APPROVED)
    assert alice.write_user_approved("Alice's private saved memory")

    bob = memory_routes.get_memory("bob@example.test")
    bob.grant_consent(memory_routes.MemoryLayer.USER_APPROVED)
    assert bob.write_user_approved("Bob's private saved memory")

    alice_workspace = alice.store.path.parent
    bob_workspace = bob.store.path.parent
    assert alice_workspace != bob_workspace
    assert "alice@example.test" not in str(alice_workspace)
    assert "bob@example.test" not in str(bob_workspace)
    assert (alice_workspace / "consent.json").exists()
    assert (bob_workspace / "consent.json").exists()

    # Recreate the account-scoped objects to simulate an application restart.
    memory_routes._layered_memories.clear()
    restored_alice = memory_routes.get_memory("alice@example.test")
    restored_bob = memory_routes.get_memory("bob@example.test")

    assert restored_alice.check_consent(memory_routes.MemoryLayer.USER_APPROVED)
    assert restored_bob.check_consent(memory_routes.MemoryLayer.USER_APPROVED)
    assert [item.content for item in restored_alice.store.all()] == [
        "Alice's private saved memory"
    ]
    assert [item.content for item in restored_bob.store.all()] == [
        "Bob's private saved memory"
    ]



def test_assistant_and_memory_api_share_the_same_account_store(tmp_path, monkeypatch):
    from pathlib import Path

    from elara.config import ElaraSettings
    from elara.providers.account_config import CentralProviderConfigStore

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    memory_routes._layered_memories.clear()

    central = CentralProviderConfigStore()
    central.set_provider("ollama", {
        "url": "http://127.0.0.1:11434",
        "model": "test-model",
    })
    settings = central.build_user_settings(
        "alice@example.test",
        ElaraSettings(),
    )
    managed_memory = memory_routes.get_memory("alice@example.test")

    assert Path(settings.memory_path) == managed_memory.store.path
    assert Path(settings.memory_path).parts[-2:] == ("data", "memories.json")


def test_clear_memory_api_only_clears_authenticated_account(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "memory-clear-test-secret")
    memory_routes._layered_memories.clear()
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("alice@example.test", "reader")
    _activate_test_user("bob@example.test", "reader")

    alice = memory_routes.get_memory("alice@example.test")
    bob = memory_routes.get_memory("bob@example.test")
    for memory in (alice, bob):
        memory.grant_consent(memory_routes.MemoryLayer.EPISODIC)
        memory.grant_consent(memory_routes.MemoryLayer.SEMANTIC)
        memory.grant_consent(memory_routes.MemoryLayer.USER_APPROVED)
        memory.add_to_working("user", "private working note")
        memory.record_episode("custom", "private episode")
        memory.add_semantic("private semantic note")
        memory.write_user_approved("private approved note")

    client = TestClient(app)
    unauthorized = client.delete("/v1/memory")
    assert unauthorized.status_code == 401

    token = _create_access_token("alice@example.test", "reader")
    response = client.delete(
        "/v1/memory",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "cleared": True,
        "counts": {
            "working": 1,
            "episodic": 1,
            "semantic": 1,
            "user_approved": 1,
        },
    }
    assert len(alice.working) == 0
    assert len(alice.episodic) == 0
    assert len(alice.semantic) == 0
    assert alice.store.all() == []
    assert alice.check_consent(memory_routes.MemoryLayer.USER_APPROVED)

    assert len(bob.working) == 1
    assert len(bob.episodic) == 1
    assert len(bob.semantic) == 1
    assert [item.content for item in bob.store.all()] == ["private approved note"]


def test_revoke_memory_consent_erases_only_that_accounts_layer_and_persists(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "memory-revoke-test-secret")
    memory_routes._layered_memories.clear()
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("alice@example.test", "reader")
    _activate_test_user("bob@example.test", "reader")

    alice = memory_routes.get_memory("alice@example.test")
    bob = memory_routes.get_memory("bob@example.test")
    layers = (
        memory_routes.MemoryLayer.WORKING,
        memory_routes.MemoryLayer.EPISODIC,
        memory_routes.MemoryLayer.SEMANTIC,
        memory_routes.MemoryLayer.USER_APPROVED,
    )

    for memory in (alice, bob):
        for layer in layers:
            memory.grant_consent(layer)
        memory.add_to_working("user", "private working note")
        memory.record_episode("custom", "private episode")
        memory.add_semantic("private semantic note")
        memory.write_user_approved("private approved note")

    token = _create_access_token("alice@example.test", "reader")
    client = TestClient(app)
    for layer in layers:
        response = client.delete(
            f"/v1/memory/consent/{layer.value}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        assert response.json() == {"revoked": True, "layer": layer.value}
        assert not alice.check_consent(layer)

    assert len(alice.working) == 0
    alice.add_to_working("user", "must not be retained after revocation")
    assert len(alice.working) == 0
    assert len(alice.episodic) == 0
    assert len(alice.semantic) == 0
    assert alice.store.all() == []

    assert len(bob.working) == 1
    assert len(bob.episodic) == 1
    assert len(bob.semantic) == 1
    assert [item.content for item in bob.store.all()] == ["private approved note"]

    # Denials survive process restart and cannot silently become consent again.
    memory_routes._layered_memories.clear()
    restored_alice = memory_routes.get_memory("alice@example.test")
    for layer in layers:
        assert not restored_alice.check_consent(layer)
        assert restored_alice._consents[layer].denied_at is not None



def test_memory_consent_requires_authentication_and_can_be_granted_per_account(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "memory-grant-test-secret")
    memory_routes._layered_memories.clear()
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("alice@example.test", "reader")

    client = TestClient(app)
    unauthenticated = client.post("/v1/memory/consent/user_approved")
    assert unauthenticated.status_code == 401

    token = _create_access_token("alice@example.test", "reader")
    response = client.post(
        "/v1/memory/consent/user_approved",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json() == {"granted": True, "layer": "user_approved"}
    assert memory_routes.get_memory("alice@example.test").check_consent(
        memory_routes.MemoryLayer.USER_APPROVED
    )


def test_task_records_cannot_be_granted_as_memory_consent(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "memory-task-grant-test-secret")
    memory_routes._layered_memories.clear()
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("alice@example.test", "reader")
    token = _create_access_token("alice@example.test", "reader")

    response = TestClient(app).post(
        "/v1/memory/consent/task",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422


def test_unlinked_guest_cannot_access_private_memory(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ELARA_JWT_SECRET", "guest-memory-isolation-test-secret")
    monkeypatch.setenv("ELARA_GUEST_ACCESS_ENABLED", "true")
    class VerifiedProviderStore:
        def list_providers(self):
            return ["gemini"]
        def get_provider(self, provider):
            return {"_elara_connection_verified": True}
    app.state.central_provider_store = VerifiedProviderStore()
    client = TestClient(app)
    created = client.post("/v1/auth/guest")
    assert created.status_code == 201

    response = client.get("/v1/memory/working")
    assert response.status_code == 403
