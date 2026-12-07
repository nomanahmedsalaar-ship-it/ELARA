"""Tests for the Agent Town visual state model (Phase 3).

Design invariant honoured here: the town only ever changes because a real
EventBus event arrives (task.created, step_* , agent.moved, runtime.started
via the bridge), or because it is seeded from the registered agent roster.
No activity is rendered out of thin air while the town is idle.
"""

import pytest

from elara.events import (
    DomainEvent,
    ExecutionError,
    PlanBuilt,
    TaskCreated,
    TaskStarted,
    TaskCompleted,
    TaskFailed,
    get_event_bus,
    set_event_bus,
)
from elara.visuals.town import AgentTown, AgentSnapshot, known_kinds


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def town():
    return AgentTown([
        {"id": "agent_0", "name": "Scout-1", "kind": "scout", "x": 1.0, "y": 2.0},
        {"id": "agent_1", "name": "Executor-1", "kind": "executor", "x": 3.0, "y": 4.0},
    ])


@pytest.fixture
def bus_singleton():
    bus = get_event_bus()
    set_event_bus(bus)
    yield bus
    set_event_bus(None)


# ---------------------------------------------------------------------------
# Seeding + queries
# ---------------------------------------------------------------------------

def test_town_seeds_from_roster():
    t = AgentTown([{"id": "a1", "name": "X", "kind": "scout", "x": 0, "y": 0}])
    snap = t.snapshot()
    assert len(snap.agents) == 1
    assert snap.agents[0].name == "X"
    assert snap.agents[0].kind == "scout"
    assert snap.agents[0].status == "idle"


def test_town_starts_empty():
    t = AgentTown()
    assert len(t.snapshot().agents) == 0


def test_known_kinds_is_exhaustive(town):
    # Only kinds that exist in the system can ever be rendered; the town
    # cannot invent new ones from events.
    kinds = known_kinds()
    assert kinds == {
        "scout", "executor", "sensory", "artisan", "quality",
        "cortex", "hippocampus", "creator", "limb", "generic",
    }


def test_snapshot_is_queryable(town):
    snap = town.snapshot()
    assert snap.event_count == 0
    assert snap.active_tasks == ()
    assert snap.updated_at


# ---------------------------------------------------------------------------
# Real events mutate the town (the only allowed mutations)
# ---------------------------------------------------------------------------

def test_task_created_creates_active_task(town):
    town.handle_event(
        TaskCreated(
            source="central_runtime",
            message="task created",
            task_id="t-1",
            goal="do the thing",
        )
    )
    tasks = town.active_tasks()
    assert len(tasks) == 1
    assert tasks[0].task_id == "t-1"
    assert tasks[0].goal == "do the thing"
    assert tasks[0].status == "pending"


def test_agent_moved_updates_position(town):
    from elara.events import AgentMoved
    town.handle_event(
        AgentMoved(
            source="agent_routes",
            message="moved Scout-1 to (2.5, 3.5)",
            agent_name="Scout-1",
            x=2.5,
            y=3.5,
        )
    )
    # Agents sorted by name: Executor-1 first, then Scout-1
    agent = town.snapshot().agents[1]  # Scout-1 is second alphabetically
    assert agent.x == 2.5
    assert agent.y == 3.5
    assert agent.status == "moving"


def test_step_started_highlights_agent(town):
    from elara.events import StepStarted
    town.handle_event(
        StepStarted(
            event_type="execution.step_started",
            source="central_runtime",
            message="step started",
            agent="Executor-1",
            tool="file_read",
            plan_id="p1",
            step_id="s1",
        )
    )
    # Executor-1 is first alphabetically
    agent = town.snapshot().agents[0]
    assert agent.highlight is True
    assert agent.status == "running"


def test_step_completed_clears_highlight(town):
    from elara.events import StepStarted, StepCompleted
    town.handle_event(
        StepStarted(
            event_type="execution.step_started",
            source="central_runtime",
            message="s",
            agent="Executor-1",
        )
    )
    town.handle_event(
        StepCompleted(
            event_type="execution.step_completed",
            source="central_runtime",
            message="s ok",
            agent="Executor-1",
            tool="file_read",
            success=True,
        )
    )
    agent = town.snapshot().agents[0]
    assert agent.highlight is False


def test_step_failed_marks_agent_failed(town):
    from elara.events import StepFailed
    town.handle_event(
        StepFailed(
            event_type="execution.step_failed",
            source="central_runtime",
            message="boom",
            agent="Executor-1",
            tool="terminal",
            error="No such file",
        )
    )
    agent = town.snapshot().agents[0]
    assert agent.status == "failed"
    assert agent.highlight is True


def test_agent_heartbeat_updates_status(town):
    town.handle_event(
        DomainEvent(event_type="agent.heartbeat", source="AgentRuntime",
                    message="Executor-1 heartbeat", severity="fine")
    )
    agent = town.snapshot().agents[0]
    assert agent.status == "running"


def test_task_created_does_not_publish_through_town(town):
    # The town observes, it neither publishes nor fabricates.
    town.handle_event(
        TaskCreated(source="central_runtime", message="m", task_id="t-x", goal="g")
    )
    snap = town.snapshot()
    assert len(snap.agents) == 2  # roster untouched


# ---------------------------------------------------------------------------
# Event log: every event is observed (observed != rendered)
# ---------------------------------------------------------------------------

def test_event_log_records_all_events(town):
    town.handle_event(TaskCreated(source="s", message="m", task_id="t1", goal="g"))
    town.handle_event(DomainEvent(event_type="memory.written", source="memory",
                                  message="note", severity="fine"))
    events = town.recent_events()
    assert len(events) == 2
    assert events[0].event_type == "task.created"
    assert events[1].event_type == "memory.written"


# ---------------------------------------------------------------------------
# Nothing fabricated: idle town stays empty of activity
# ---------------------------------------------------------------------------

def test_idle_town_has_no_animation_state():
    town = AgentTown()
    snap = town.snapshot()
    for a in snap.agents:
        assert a.status == "idle"
        assert a.highlight is False


def test_fabricated_event_is_never_handled(town):
    # Events that carry no visual meaning are still logged, never rendered.
    town.handle_event(DomainEvent(event_type="memory.saved", source="memory",
                                  message="note", severity="fine"))
    snap = town.snapshot()
    # Roster is unchanged; nothing rendered.
    assert len(snap.agents) == 2
    assert snap.event_count == 1


def test_task_lifecycle_updates_account_town_status(town):
    town.handle_event(TaskCreated(
        source="member-a", message="created", task_id="task-1", goal="private goal"
    ))
    town.handle_event(TaskStarted(
        source="member-a", message="started", task_id="task-1", goal="private goal"
    ))
    assert town.active_tasks()[0].status == "running"

    town.handle_event(TaskCompleted(
        source="member-a", message="completed", task_id="task-1", goal="private goal"
    ))
    completed = town.active_tasks()[0]
    assert completed.status == "completed"
    assert completed.completed_at

    town.handle_event(TaskCreated(
        source="member-a", message="created", task_id="task-2", goal="another task"
    ))
    town.handle_event(TaskFailed(
        source="member-a", message="failed", task_id="task-2", goal="another task",
        error="sensitive exception detail",
    ))
    failed = next(task for task in town.active_tasks() if task.task_id == "task-2")
    assert failed.status == "failed"
    assert failed.completed_at
    assert "sensitive exception detail" not in str(failed.to_dict())


def test_agent_moved_resolves_account_agent_by_stable_id():
    from elara.events import AgentMoved

    town = AgentTown([
        {"id": "agent-uuid-1", "name": "Scout-1", "kind": "scout", "x": 1, "y": 2}
    ])
    town.handle_event(AgentMoved(
        source="agent_routes",
        message="moved agent-uuid-1 to (8, 9)",
        agent_name="agent-uuid-1",
        x=8,
        y=9,
    ))

    agent = town.snapshot().agents[0]
    assert agent.id == "agent-uuid-1"
    assert agent.name == "Scout-1"
    assert (agent.x, agent.y) == (8, 9)
    assert agent.status == "moving"


def test_sync_agents_adds_late_agents_without_resetting_existing_visual_state():
    from elara.events import AgentMoved

    town = AgentTown([
        {"id": "first-id", "name": "First", "kind": "scout", "x": 1, "y": 2}
    ])
    town.handle_event(AgentMoved(
        source="agent_routes",
        message="move first",
        agent_name="first-id",
        x=7,
        y=8,
    ))

    town.sync_agents([
        {"id": "first-id", "name": "First", "kind": "scout", "x": 0, "y": 0},
        {"id": "late-id", "name": "Late Agent", "kind": "executor", "x": 3, "y": 4},
    ])

    agents = {agent.id: agent for agent in town.snapshot().agents}
    assert set(agents) == {"first-id", "late-id"}
    assert (agents["first-id"].x, agents["first-id"].y) == (7, 8)
    assert agents["first-id"].status == "moving"
    assert agents["late-id"].name == "Late Agent"
    assert (agents["late-id"].x, agents["late-id"].y) == (3, 4)
    assert agents["late-id"].status == "idle"
