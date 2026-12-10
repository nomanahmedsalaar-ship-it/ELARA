"""Tests for the Task API endpoints."""

from __future__ import annotations

import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

import pytest
from fastapi.testclient import TestClient

from elara.api.server import app, init_task_store, get_task_store
import elara.api.server as server
from elara.tasks import TaskStatus, TaskPriority
from elara.tasks.repository import TaskStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Create an authenticated test client with isolated task and user stores."""
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "elara-data"))
    db_path = str(tmp_path / "test_tasks.db")
    init_task_store(db_path)

    # Task routes are account-scoped and the API middleware requires a real
    # active-user credential. Seed a test-only account in the isolated DB and
    # issue a normal signed JWT rather than weakening authentication in tests.
    from elara.api import auth_routes

    email = "task-api-test@example.com"
    auth_routes._persist_user({
        "email": email,
        "password": auth_routes._hash_password("TestOnly!Password123"),
        "role": "admin",
        "name": "Task API Test",
        "created_at": "2026-01-01T00:00:00+00:00",
    })
    token = auth_routes._create_access_token(email, "admin")

    # Create some test data owned by the authenticated test account.
    store = get_task_store()
    from elara.tasks import create_task, complete_task

    t1 = create_task(store, "Test task 1", priority=1, owner_id=email)
    t2 = create_task(store, "Test task 2", priority=0, owner_id=email)
    complete_task(store, t2.id, "Done")

    yield TestClient(app, headers={"Authorization": f"Bearer {token}"})

class TestTaskCreation:
    def test_create_task_success(self, client):
        response = client.post("/tasks", json={
            "goal": "My background task",
            "priority": "high",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["goal"] == "My background task"
        assert data["status"] == "pending"
        assert data["priority"] == "high"
        assert data["id"] is not None

    def test_create_task_default_priority(self, client):
        response = client.post("/tasks", json={
            "goal": "Default priority task",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["priority"] == "medium"

    def test_create_task_empty_goal_rejected(self, client):
        response = client.post("/tasks", json={
            "goal": "",
        })
        assert response.status_code == 422

    def test_create_task_whitespace_goal_rejected(self, client):
        response = client.post("/tasks", json={
            "goal": "   ",
        })
        assert response.status_code == 400

    def test_create_task_with_metadata(self, client):
        response = client.post("/tasks", json={
            "goal": "Task with metadata",
            "metadata": {"key": "value", "number": 42},
        })
        assert response.status_code == 201
        data = response.json()
        assert data["metadata"] == {"key": "value", "number": 42}


class TestTaskList:
    def test_list_tasks_empty(self, client):
        response = client.get("/tasks")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 2  # We created 2 in fixture
        assert len(data["tasks"]) >= 2

    def test_list_tasks_filter_by_status(self, client):
        response = client.get("/tasks", params={"status": "pending"})
        assert response.status_code == 200
        data = response.json()
        for task in data["tasks"]:
            assert task["status"] == "pending"

    def test_list_tasks_filter_by_priority(self, client):
        response = client.get("/tasks", params={"priority": "high"})
        assert response.status_code == 200
        data = response.json()
        for task in data["tasks"]:
            assert task["priority"] == "high"

    def test_list_tasks_with_pagination(self, client):
        response = client.get("/tasks", params={"page": 1, "page_size": 1})
        assert response.status_code == 200
        data = response.json()
        assert len(data["tasks"]) <= 1
        assert data["page"] == 1
        assert data["page_size"] == 1


class TestTaskDetail:
    def test_get_task_success(self, client):
        # First create a task
        create_resp = client.post("/tasks", json={"goal": "Test get task"})
        task_id = create_resp.json()["id"]

        response = client.get(f"/tasks/{task_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == task_id
        assert data["goal"] == "Test get task"

    def test_get_task_not_found(self, client):
        response = client.get("/tasks/nonexistent-id")
        assert response.status_code == 404


class TestTaskCancellation:
    def test_cancel_pending_task(self, client):
        create_resp = client.post("/tasks", json={"goal": "Cancel me"})
        task_id = create_resp.json()["id"]

        response = client.delete(f"/tasks/{task_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "cancelled"
        assert data["message"] == "Task cancelled"

        # Verify it's cancelled
        get_resp = client.get(f"/tasks/{task_id}")
        assert get_resp.json()["status"] == "cancelled"

    def test_cancel_already_completed_task(self, client):
        # Get ID of completed task from fixture
        list_resp = client.get("/tasks", params={"status": "completed"})
        task_id = list_resp.json()["tasks"][0]["id"]

        response = client.delete(f"/tasks/{task_id}")
        assert response.status_code == 409

    def test_cancel_nonexistent_task(self, client):
        response = client.delete("/tasks/nonexistent")
        assert response.status_code == 404


class TestTaskApproval:
    def test_approve_waiting_approval_task(self, client):
        # Create a task and put it in waiting_approval state
        create_resp = client.post("/tasks", json={"goal": "Approval test"})
        task_id = create_resp.json()["id"]

        store = get_task_store()
        from elara.tasks import set_waiting_approval
        set_waiting_approval(store, task_id, "req-test-123")

        # Approve the task
        response = client.post(f"/tasks/{task_id}/approval", json={
            "response": "yes",
            "session_id": "task-api-test-session",
            "user_id": "task-api-test@example.com",
        })
        assert response.status_code == 503
        assert "Signed Guardian approval is not configured" in response.json()["detail"]
        assert store.get(task_id).status.value == "waiting_approval"

    def test_deny_waiting_approval_task_cancels(self, client):
        create_resp = client.post("/tasks", json={"goal": "Approval denial test"})
        task_id = create_resp.json()["id"]

        store = get_task_store()
        from elara.tasks import set_waiting_approval
        set_waiting_approval(store, task_id, "req-deny-api")

        response = client.post(
            f"/tasks/{task_id}/approval",
            json={"response": "no", "session_id": "task-api-test-session", "user_id": "task-api-test@example.com"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "cancelled"
        assert data["message"] == "Approval denied. Task cancelled."
    def test_deny_waiting_approval_with_worker_delegates_to_worker(self, client, monkeypatch):
        create_resp = client.post("/tasks", json={"goal": "Worker denial test"})
        task_id = create_resp.json()["id"]

        store = get_task_store()
        from elara.tasks import set_waiting_approval
        set_waiting_approval(store, task_id, "req-worker-deny")

        task = store.get(task_id)
        task.metadata["current_step_id"] = "step-1"
        store.update(task)

        class FakeWorker:
            def __init__(self):
                self.calls = []

            def resume_approved_task(self, received_task_id, response):
                self.calls.append((received_task_id, response))
                from elara.tasks import cancel_task
                cancel_task(store, received_task_id)

        worker = FakeWorker()
        monkeypatch.setattr(server, "task_worker", worker)

        response = client.post(
            f"/tasks/{task_id}/approval",
            json={"response": "no", "session_id": "task-api-test-session", "user_id": "task-api-test@example.com"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "cancelled"
        assert data["message"] == "Approval denied. Task cancelled."
        assert worker.calls == [(task_id, "no")]

    def test_approve_non_waiting_task(self, client):
        # Create a pending task (not waiting_approval)
        create_resp = client.post("/tasks", json={"goal": "Wrong state"})
        task_id = create_resp.json()["id"]

        response = client.post(f"/tasks/{task_id}/approval", json={
            "response": "yes",
            "session_id": "task-api-test-session",
            "user_id": "task-api-test@example.com",
        })
        assert response.status_code == 409

    def test_approve_nonexistent_task(self, client):
        response = client.post("/tasks/nonexistent/approval", json={
            "response": "yes",
            "session_id": "task-api-test-session",
            "user_id": "task-api-test@example.com",
        })
        assert response.status_code == 404

    def test_approve_with_invalid_response(self, client):
        create_resp = client.post("/tasks", json={"goal": "Test"})
        task_id = create_resp.json()["id"]

        store = get_task_store()
        from elara.tasks import set_waiting_approval
        set_waiting_approval(store, task_id, "req-test")

        response = client.post(f"/tasks/{task_id}/approval", json={
            "response": "maybe",
        })
        assert response.status_code == 400


class TestScheduleManagement:
    def test_create_schedule(self, client):
        response = client.post("/schedules", json={
            "name": "daily_backup",
            "cron": "0 2 * * *",
            "task_goal": "Run backup",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "daily_backup"
        assert data["cron"] == "0 2 * * *"
        assert data["task_goal"] == "Run backup"
        assert data["enabled"] is True

    def test_list_schedules(self, client):
        # Create a schedule first
        client.post("/schedules", json={
            "name": "test_sched",
            "cron": "* * * * *",
            "task_goal": "Test",
        })

        response = client.get("/schedules")
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1
        assert data[0]["name"] == "test_sched"

    def test_get_schedule(self, client):
        create_resp = client.post("/schedules", json={
            "name": "get_test",
            "cron": "0 0 * * 0",
            "task_goal": "Weekly",
        })
        schedule_id = create_resp.json()["id"]

        response = client.get(f"/schedules/{schedule_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == schedule_id

    def test_get_schedule_not_found(self, client):
        response = client.get("/schedules/nonexistent")
        assert response.status_code == 404

    def test_delete_schedule(self, client):
        create_resp = client.post("/schedules", json={
            "name": "delete_me",
            "cron": "* * * * *",
            "task_goal": "Delete",
        })
        schedule_id = create_resp.json()["id"]

        response = client.delete(f"/schedules/{schedule_id}")
        assert response.status_code == 200

        get_resp = client.get(f"/schedules/{schedule_id}")
        assert get_resp.status_code == 404

    def test_delete_schedule_not_found(self, client):
        response = client.delete("/schedules/nonexistent")
        assert response.status_code == 404

    def test_update_schedule(self, client):
        create_resp = client.post("/schedules", json={
            "name": "update_test",
            "cron": "0 0 * * *",
            "task_goal": "Daily",
        })
        schedule_id = create_resp.json()["id"]

        response = client.patch(f"/schedules/{schedule_id}", json={
            "enabled": False,
        })
        assert response.status_code == 200
        data = response.json()
        assert data["enabled"] is False


class TestTaskHealth:
    def test_task_health_endpoint(self, client):
        response = client.get("/tasks/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "pending_tasks" in data
        assert "recoverable_tasks" in data


