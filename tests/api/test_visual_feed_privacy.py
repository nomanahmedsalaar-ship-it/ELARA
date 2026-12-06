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
    assert '"data": _account_safe_town_snapshot()' in source
    assert '"data": snap.to_dict()' not in source
