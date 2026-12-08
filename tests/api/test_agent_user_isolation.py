"""Regression tests for account-isolated agent APIs."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from elara.api import agent_routes, auth_routes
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



from elara.api.server import app


def test_agent_positions_are_isolated_per_authenticated_account(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("agent-a@example.test", "reader")
    _activate_test_user("agent-b@example.test", "reader")
    registries = {}

    def registry_for(owner_id):
        return registries.setdefault(owner_id, SimpleNamespace(_agents={}))

    monkeypatch.setattr(agent_routes, "_get_registry", registry_for)
    registries["agent-a@example.test"] = SimpleNamespace(
        _agents={
            "private-a": {
                "id": "private-a", "name": "A private agent", "kind": "scout",
                "x": 1, "y": 2, "status": "idle", "last_seen": 1,
            }
        }
    )
    registries["agent-b@example.test"] = SimpleNamespace(
        _agents={
            "private-b": {
                "id": "private-b", "name": "B private agent", "kind": "scout",
                "x": 3, "y": 4, "status": "idle", "last_seen": 1,
            }
        }
    )
    client = TestClient(app)
    token_a = auth_routes._create_access_token("agent-a@example.test", "reader")
    token_b = auth_routes._create_access_token("agent-b@example.test", "reader")

    a = client.get("/v1/agents/positions", headers={"Authorization": f"Bearer {token_a}"})
    b = client.get("/v1/agents/positions", headers={"Authorization": f"Bearer {token_b}"})

    assert a.status_code == b.status_code == 200
    assert [x["id"] for x in a.json()["agents"]] == ["private-a"]
    assert [x["id"] for x in b.json()["agents"]] == ["private-b"]


def test_agent_move_cannot_modify_another_users_agent(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("agent-owner@example.test", "reader")
    _activate_test_user("agent-outsider@example.test", "reader")
    registries = {
        "agent-owner@example.test": SimpleNamespace(
            _agents={
                "owned-agent": {
                    "id": "owned-agent", "x": 0, "y": 0,
                    "last_seen": 1, "status": "idle",
                }
            }
        ),
        "agent-outsider@example.test": SimpleNamespace(_agents={}),
    }
    monkeypatch.setattr(agent_routes, "_get_registry", lambda owner: registries[owner])
    client = TestClient(app)
    owner_token = auth_routes._create_access_token("agent-owner@example.test", "reader")
    outsider_token = auth_routes._create_access_token("agent-outsider@example.test", "reader")

    denied = client.post(
        "/v1/agents/move",
        json={"agent_id": "owned-agent", "x": 9, "y": 9},
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    allowed = client.post(
        "/v1/agents/move",
        json={"agent_id": "owned-agent", "x": 5, "y": 6},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    assert denied.status_code == 404
    assert allowed.status_code == 200
    assert registries["agent-owner@example.test"]._agents["owned-agent"]["x"] == 5
    assert registries["agent-owner@example.test"]._agents["owned-agent"]["y"] == 6


def test_agent_routes_reject_unauthenticated_requests():
    client = TestClient(app)
    assert client.get("/v1/agents/positions").status_code == 401
    assert client.post(
        "/v1/agents/move",
        json={"agent_id": "x", "x": 1, "y": 2},
    ).status_code == 401


def test_agent_move_event_is_published_only_to_owning_account(monkeypatch, tmp_path):
    from elara.events import EventBusRegistry

    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("event-owner@example.test", "reader")
    registry = EventBusRegistry()
    monkeypatch.setattr(agent_routes, "_event_bus_registry", registry)
    monkeypatch.setattr(
        agent_routes,
        "_get_registry",
        lambda owner: SimpleNamespace(_agents={
            "owned-agent": {
                "id": "owned-agent", "x": 0, "y": 0,
                "last_seen": 1, "status": "idle",
            }
        }),
    )

    owner_events, other_events = [], []
    registry.for_owner("event-owner@example.test").subscribe(owner_events.append)
    registry.for_owner("other@example.test").subscribe(other_events.append)
    token = auth_routes._create_access_token("event-owner@example.test", "reader")

    response = TestClient(app).post(
        "/v1/agents/move",
        json={"agent_id": "owned-agent", "x": 7, "y": 8},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert len(owner_events) == 1
    assert owner_events[0].agent_name == "owned-agent"
    assert other_events == []
