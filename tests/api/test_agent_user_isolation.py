"""Regression tests for account-isolated agent APIs."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from elara.api import agent_routes, auth_routes
from elara.api.server import app


def test_agent_positions_are_isolated_per_authenticated_account(monkeypatch):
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


def test_agent_move_cannot_modify_another_users_agent(monkeypatch):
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
