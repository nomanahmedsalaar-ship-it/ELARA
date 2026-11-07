"""Regression tests for the Phase 9 delegation lifecycle audit.

Covers the five bugs fixed in `fix: delegation lifecycle bugs`:

1. delegate_task._execute_and_wait read ``result.outcome.result``, an attribute
   that ``ExecutionOutcome`` does not have (fixed: use ``step_results``).
2. supervisor.Subtask is no longer a frozen dataclass, so the "running"/
   "completed" status updates in ``execute_plan`` no longer raise.
3. DelegateTaskTool.__init__ no longer auto-loads the persistent snapshot, so
   a fresh instance starts empty instead of with stale tasks from a previous
   run.
4. The "create" output JSON now includes the task metadata.
5. The "wait" output JSON now includes the task timestamps.
"""

from __future__ import annotations

import json
import types
from pathlib import Path

from elara.agents.supervisor import SupervisorAgent
from elara.execution.context import ExecutionContext
from elara.execution.goal import ExecutionGoal
from elara.execution.service import ExecutionResult

from elara.tools.delegate_task import DelegateTaskTool, DelegatedTask  # noqa: F401


# ---- helpers ---------------------------------------------------------


def _make_tool(workspace: Path) -> DelegateTaskTool:
    return DelegateTaskTool(workspace=workspace)


def _stale_snapshot(tmp_path: Path) -> None:
    data = [
        {
            "id": "stale-1",
            "parent_task_id": None,
            "description": "stale from a previous run",
            "agent_name": None,
            "capabilities": [],
            "status": "pending",
            "created_at": "",
            "started_at": None,
            "completed_at": None,
            "result": None,
            "error": None,
            "metadata": {},
        }
    ]
    (tmp_path / ".elara_delegated_tasks.json").write_text(
        json.dumps(data), encoding="utf-8"
    )


# ---- bug 1: outcome.result does not exist on ExecutionOutcome ---------


def test_execute_and_wait_handles_outcome_without_result_attr(tmp_path):
    tool = _make_tool(tmp_path)
    task = DelegatedTask(
        id="t1",
        parent_task_id=None,
        description="do the work",
        agent_name=None,
        capabilities=(),
        metadata={},
    )
    # A realistic outcome exposes success/error/step_results but no `.result`.
    outcome = types.SimpleNamespace(success=True, error=None, step_results=())
    fake_result = types.SimpleNamespace(outcome=outcome)

    class FakeService:
        def execute(self, goal):
            return fake_result

    tool._execution_service = FakeService()

    result = tool._execute_and_wait(task, timeout=5)

    assert result.success is True
    assert task.status == "completed"
    # No AttributeError and a sensible fallback when the outcome carries no
    # `.result` value.
    assert task.result == "Completed"


# ---- bug 2: Subtask is no longer frozen ------------------------------


def test_execute_plan_no_longer_mutates_frozen_subtask():
    from unittest.mock import MagicMock

    supervisor = SupervisorAgent()
    orchestrator = MagicMock()
    supervisor.set_orchestrator(orchestrator)
    orchestrator.build_agent_context = MagicMock(return_value=MagicMock())
    runtime = MagicMock(start=MagicMock(), complete=MagicMock(), fail=MagicMock())
    orchestrator._get_runtime = MagicMock(return_value=runtime)
    orchestrator.planning_service = MagicMock()
    orchestrator.planning_service.execute.return_value = ExecutionResult(
        context=ExecutionContext(),
        state=type(
            "ExecutionState",
            (),
            {
                "status": type("ExecutionStatus", (), {"value": "completed"})(),
                "completed_steps": ["subtask_1"],
                "error": None,
                "current_step_id": None,
            },
        )(),
        results=(),
    )

    goal = ExecutionGoal(description="Create a file", capabilities=())
    outcome = supervisor.execute_plan(goal)

    assert outcome.state.status.value == "completed"
    assert supervisor.get_subtask_status("subtask_1").status == "completed"


# ---- bug 3: fresh tool starts empty, ignoring stale snapshot ----------

def test_new_tool_starts_without_stale_snapshot(tmp_path):
    _stale_snapshot(tmp_path)
    tool = DelegateTaskTool(workspace=tmp_path)

    assert tool._tasks == {}


# ---- bug 4: create output includes metadata ---------------------------


def test_create_output_includes_metadata(tmp_path):
    tool = _make_tool(tmp_path)
    metadata = {"kind": "report", "priority": 2}
    result = tool.execute(
        action="create",
        description="Generate report",
        capabilities=json.dumps([]),
        metadata={"kind": "report", "priority": 2},
    )

    assert result.success
    data = json.loads(result.output)
    assert data["metadata"] == metadata


# ---- bug 5: wait output includes timestamps ---------------------------


def test_wait_output_includes_timestamps(tmp_path):
    tool = _make_tool(tmp_path)
    create = tool.execute(
        action="create", description="wait me", capabilities=json.dumps([])
    )
    task_id = json.loads(create.output)["id"]

    started_at = "2026-11-07T11:59:00+00:00"
    completed_at = "2026-11-07T12:00:00+00:00"
    with tool._lock:
        tool._tasks[task_id].status = "completed"
        tool._tasks[task_id].result = "done"
        tool._tasks[task_id].started_at = started_at
        tool._tasks[task_id].completed_at = completed_at
        tool._save()

    result = tool.execute(action="wait", id=task_id, timeout=1)

    assert result.success
    data = json.loads(result.output)
    assert data["status"] == "completed"
    assert data["result"] == "done"
    assert data["created_at"] == tool._tasks[task_id].created_at
    assert data["started_at"] == started_at
    assert data["completed_at"] == completed_at
