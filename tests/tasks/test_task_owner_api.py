"""API regression tests for account-owned tasks and schedules."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from elara.api.server import app, init_task_store, get_task_store
from elara.api.auth_routes import _create_access_token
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



from elara.tasks import set_waiting_approval


@pytest.fixture
def api_clients(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("a@example.test", "editor")
    _activate_test_user("b@example.test", "editor")
    init_task_store(str(tmp_path / "owned_tasks.db"))
    client_a = TestClient(app)
    client_b = TestClient(app)
    headers_a = {"Authorization": f"Bearer {_create_access_token('a@example.test', 'editor')}"}
    headers_b = {"Authorization": f"Bearer {_create_access_token('b@example.test', 'editor')}"}
    return client_a, client_b, headers_a, headers_b


def test_task_create_uses_jwt_owner_and_list_is_scoped(api_clients):
    client_a, client_b, headers_a, headers_b = api_clients

    created_a = client_a.post(
        "/tasks",
        headers=headers_a,
        json={"goal": "A private task", "metadata": {"owner_id": "b@example.test"}},
    )
    created_b = client_b.post(
        "/tasks", headers=headers_b, json={"goal": "B private task"}
    )

    assert created_a.status_code == 201
    assert created_b.status_code == 201
    store = get_task_store()
    assert store.get(created_a.json()["id"]).owner_id == "a@example.test"
    assert store.get(created_b.json()["id"]).owner_id == "b@example.test"

    list_a = client_a.get("/tasks", headers=headers_a).json()
    list_b = client_b.get("/tasks", headers=headers_b).json()
    assert [task["goal"] for task in list_a["tasks"]] == ["A private task"]
    assert [task["goal"] for task in list_b["tasks"]] == ["B private task"]


def test_other_user_cannot_read_or_cancel_task(api_clients):
    client_a, client_b, headers_a, headers_b = api_clients
    created = client_a.post(
        "/tasks", headers=headers_a, json={"goal": "Owner-only task"}
    )
    task_id = created.json()["id"]

    assert client_b.get(f"/tasks/{task_id}", headers=headers_b).status_code == 404
    assert client_b.delete(f"/tasks/{task_id}", headers=headers_b).status_code == 404
    assert get_task_store().get(task_id).status.value == "pending"


def test_other_user_cannot_approve_task(api_clients):
    client_a, client_b, headers_a, headers_b = api_clients
    created = client_a.post(
        "/tasks", headers=headers_a, json={"goal": "Approval-owned task"}
    )
    task_id = created.json()["id"]
    set_waiting_approval(get_task_store(), task_id, "approval-request")

    response = client_b.post(
        f"/tasks/{task_id}/approval",
        headers=headers_b,
        json={
            "response": "yes",
            "session_id": "session-b",
            "user_id": "b@example.test",
        },
    )
    assert response.status_code == 404
    assert get_task_store().get(task_id).status.value == "waiting_approval"


def test_schedules_are_private_and_owner_scoped(api_clients):
    client_a, client_b, headers_a, headers_b = api_clients
    created = client_a.post(
        "/schedules",
        headers=headers_a,
        json={"name": "private-a", "cron": "* * * * *", "task_goal": "A schedule"},
    )
    assert created.status_code == 201
    schedule_id = created.json()["id"]
    created_b = client_b.post(
        "/schedules",
        headers=headers_b,
        json={"name": "private-a", "cron": "* * * * *", "task_goal": "B schedule"},
    )
    assert created_b.status_code == 201
    assert created_b.json()["id"] != schedule_id

    schedules_a = client_a.get("/schedules", headers=headers_a).json()
    schedules_b = client_b.get("/schedules", headers=headers_b).json()
    assert [item["id"] for item in schedules_a] == [schedule_id]
    assert [item["id"] for item in schedules_b] == [created_b.json()["id"]]
    assert client_b.get(
        f"/schedules/{schedule_id}", headers=headers_b
    ).status_code == 404
    assert client_b.patch(
        f"/schedules/{schedule_id}",
        headers=headers_b,
        json={"enabled": False},
    ).status_code == 404
    assert client_b.delete(
        f"/schedules/{schedule_id}", headers=headers_b
    ).status_code == 404
    assert get_task_store().get_schedule_for_owner(
        schedule_id, "a@example.test"
    )["owner_id"] == "a@example.test"


def test_task_approval_accepts_browser_cookie_session(api_clients):
    client_a, _client_b, headers_a, _headers_b = api_clients
    created = client_a.post(
        "/tasks", headers=headers_a, json={"goal": "Cookie approval task"}
    )
    task_id = created.json()["id"]
    set_waiting_approval(get_task_store(), task_id, "approval-request")
    token = headers_a["Authorization"].removeprefix("Bearer ")
    response = client_a.post(
        f"/tasks/{task_id}/approval",
        headers={
            "Origin": "http://testserver",
            "Cookie": f"elara_access_token={token}",
        },
        json={
            "response": "yes",
            "session_id": "browser-session",
            "user_id": "a@example.test",
        },
    )
    assert response.status_code == 503
    assert get_task_store().get(task_id).status.value == "waiting_approval"


def test_task_store_defaults_to_platform_data_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path / "elara-data"))
    init_task_store()
    assert get_task_store().db_path == tmp_path / "elara-data" / "tasks.db"
