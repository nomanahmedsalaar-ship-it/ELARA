"""Regression tests: process-wide visual events must not leak across accounts."""

from types import SimpleNamespace

from elara.api import visual_routes
from elara.events import DomainEvent, TaskCreated
from elara.visuals.town import AgentTown


def test_town_snapshot_exposes_only_non_sensitive_agent_topology(monkeypatch):
    town = AgentTown([
        {"id": "agent-1", "name": "Scout-1", "kind": "scout", "x": 1, "y": 2}
    ])
    town.handle_event(
        TaskCreated(
            source="member-a",
            message="private task",
            task_id="private-task-1",
            goal="private family information",
        )
    )
    town.handle_event(
        DomainEvent(
            event_type="private.note",
            source="member-a",
            message="private event content",
        )
    )
    monkeypatch.setattr(
        visual_routes,
        "_get_bridge",
        lambda: SimpleNamespace(town=lambda: town),
    )

    snapshot = visual_routes._account_safe_town_snapshot()

    assert snapshot["active_tasks"] == []
    assert snapshot["event_count"] == 0
    assert all(agent["status"] == "idle" for agent in snapshot["agents"])
    assert all(agent["last_event"] == "" for agent in snapshot["agents"])
    assert "private family information" not in repr(snapshot)
    assert "private event content" not in repr(snapshot)


def test_visual_event_log_never_returns_process_wide_private_events(monkeypatch):
    monkeypatch.setattr(
        visual_routes,
        "_get_bridge",
        lambda: SimpleNamespace(
            recent_events=lambda limit: [
                {"message": "private member task", "source": "member-a"}
            ]
        ),
    )

    assert visual_routes.visual_event_log(limit=50) == {"events": []}


def test_visual_websocket_uses_sanitized_snapshot():
    import inspect

    source = inspect.getsource(visual_routes.register_routes)
    assert '"data": account_bridge.town().snapshot().to_dict()' in source
    assert '"data": _account_safe_town_snapshot()' not in source


def test_account_visual_bridges_subscribe_only_to_their_own_event_bus(monkeypatch):
    from elara.events import EventBusRegistry

    registry = EventBusRegistry()
    monkeypatch.setattr(visual_routes, "_event_bus_registry", registry)
    monkeypatch.setattr(visual_routes, "_account_bridges", {})
    bridge_a = visual_routes._get_account_bridge("member-a")
    bridge_b = visual_routes._get_account_bridge("member-b")
    received = []
    bridge_a.subscribe(received.append)

    registry.for_owner("member-a").publish(
        DomainEvent(
            event_type="private.activity",
            source="member-a",
            message="member A event",
        )
    )
    registry.for_owner("member-b").publish(
        DomainEvent(
            event_type="private.activity",
            source="member-b",
            message="member B event",
        )
    )

    assert bridge_a is not bridge_b
    assert bridge_a.event_bus is registry.for_owner("member-a")
    assert bridge_b.event_bus is registry.for_owner("member-b")
    assert received == []  # Non-visual event types are not broadcast.

    from elara.events import TaskCreated
    registry.for_owner("member-a").publish(
        TaskCreated(
            source="member-a",
            message="task created",
            task_id="task-a",
            goal="private goal A",
        )
    )
    assert len(received) == 1
    assert b"private goal A" in received[0]

    bridge_a.close()
    bridge_b.close()


def test_visual_route_registration_accepts_account_event_bus_registry():
    import inspect

    signature = inspect.signature(visual_routes.register_routes)
    assert "event_bus_registry" in signature.parameters


def test_account_visual_bridge_seeds_only_the_owners_real_agent_roster(monkeypatch):
    from elara.events import EventBusRegistry

    registry = EventBusRegistry()
    monkeypatch.setattr(visual_routes, "_event_bus_registry", registry)
    monkeypatch.setattr(visual_routes, "_account_bridges", {})
    monkeypatch.setattr(
        "elara.api.agent_routes._get_registry",
        lambda owner: SimpleNamespace(_agents={
            f"{owner}-agent": {
                "id": f"{owner}-agent",
                "name": f"{owner}-scout",
                "kind": "scout",
                "x": 11,
                "y": 12,
            }
        }),
    )

    bridge_a = visual_routes._get_account_bridge("member-a")
    bridge_b = visual_routes._get_account_bridge("member-b")
    snapshot_a = bridge_a.town().snapshot().to_dict()
    snapshot_b = bridge_b.town().snapshot().to_dict()

    assert [agent["id"] for agent in snapshot_a["agents"]] == ["member-a-agent"]
    assert [agent["id"] for agent in snapshot_b["agents"]] == ["member-b-agent"]
    assert snapshot_a["agents"][0]["name"] == "member-a-scout"
    assert snapshot_b["agents"][0]["name"] == "member-b-scout"
    assert bridge_a.town() is not bridge_b.town()

    bridge_a.close()
    bridge_b.close()


def test_account_visual_town_receives_only_its_own_agent_movement(monkeypatch):
    from elara.events import AgentMoved, EventBusRegistry

    registry = EventBusRegistry()
    monkeypatch.setattr(visual_routes, "_event_bus_registry", registry)
    monkeypatch.setattr(visual_routes, "_account_bridges", {})
    rosters = {
        "member-a": {"id": "a-id", "name": "a-agent", "kind": "scout", "x": 0, "y": 0},
        "member-b": {"id": "b-id", "name": "b-agent", "kind": "scout", "x": 0, "y": 0},
    }
    monkeypatch.setattr(
        "elara.api.agent_routes._get_registry",
        lambda owner: SimpleNamespace(_agents={rosters[owner]["id"]: rosters[owner]}),
    )
    bridge_a = visual_routes._get_account_bridge("member-a")
    bridge_b = visual_routes._get_account_bridge("member-b")

    registry.for_owner("member-a").publish(AgentMoved(
        source="agent_routes",
        message="move a-agent",
        agent_name="a-id",
        x=4,
        y=5,
    ))

    state_a = bridge_a.town().snapshot().to_dict()["agents"]
    state_b = bridge_b.town().snapshot().to_dict()["agents"]
    assert (state_a[0]["x"], state_a[0]["y"]) == (4, 5)
    assert (state_b[0]["x"], state_b[0]["y"]) == (0, 0)

    bridge_a.close()
    bridge_b.close()


def test_account_visual_bridge_picks_up_agents_registered_after_first_connect(monkeypatch):
    from elara.events import EventBusRegistry

    registry = EventBusRegistry()
    monkeypatch.setattr(visual_routes, "_event_bus_registry", registry)
    monkeypatch.setattr(visual_routes, "_account_bridges", {})
    agents = {}
    monkeypatch.setattr(
        "elara.api.agent_routes._get_registry",
        lambda owner: SimpleNamespace(_agents=agents),
    )

    bridge = visual_routes._get_account_bridge("late-member")
    assert bridge.town().snapshot().agents == ()

    agents["late-id"] = {
        "id": "late-id", "name": "Late Scout", "kind": "scout",
        "x": 5, "y": 6, "status": "idle",
    }
    same_bridge = visual_routes._get_account_bridge("late-member")
    snapshot = same_bridge.town().snapshot()

    assert same_bridge is bridge
    assert len(snapshot.agents) == 1
    assert snapshot.agents[0].id == "late-id"
    assert snapshot.agents[0].name == "Late Scout"
    assert (snapshot.agents[0].x, snapshot.agents[0].y) == (5, 6)
    bridge.close()
