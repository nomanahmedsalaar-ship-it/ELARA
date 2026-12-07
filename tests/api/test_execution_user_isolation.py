"""Regression tests for account-scoped execution endpoints."""

from fastapi.testclient import TestClient

from elara.api.server import app, init_task_store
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





def test_execution_views_expose_only_authenticated_users_tasks(tmp_path, monkeypatch):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("exec-a@example.test", "editor")
    _activate_test_user("exec-b@example.test", "editor")
    init_task_store(str(tmp_path / "execution-isolation.db"))
    client = TestClient(app)
    headers_a = {"Authorization": f"Bearer {_create_access_token('exec-a@example.test', 'editor')}"}
    headers_b = {"Authorization": f"Bearer {_create_access_token('exec-b@example.test', 'editor')}"}

    created_a = client.post("/tasks", headers=headers_a, json={"goal": "A private execution"})
    created_b = client.post("/tasks", headers=headers_b, json={"goal": "B private execution"})
    assert created_a.status_code == 201
    assert created_b.status_code == 201
    task_a = created_a.json()["id"]
    task_b = created_b.json()["id"]

    for endpoint in (
        "/v1/execution/checkpoints",
        "/v1/execution/tasks/recoverable",
    ):
        response_a = client.get(endpoint, headers=headers_a)
        response_b = client.get(endpoint, headers=headers_b)
        assert response_a.status_code == 200
        assert response_b.status_code == 200
        ids_a = {item.get("task_id") or item.get("id") for item in response_a.json()}
        ids_b = {item.get("task_id") or item.get("id") for item in response_b.json()}
        assert task_a in ids_a
        assert task_b not in ids_a
        assert task_b in ids_b
        assert task_a not in ids_b

    stats_a = client.get("/v1/execution/stats", headers=headers_a)
    stats_b = client.get("/v1/execution/stats", headers=headers_b)
    assert stats_a.status_code == stats_b.status_code == 200
    assert stats_a.json()["recoverable_tasks"] == 1
    assert stats_b.json()["recoverable_tasks"] == 1


def test_execution_views_require_authentication(tmp_path):
    init_task_store(str(tmp_path / "execution-auth.db"))
    client = TestClient(app)
    for endpoint in (
        "/v1/execution/checkpoints",
        "/v1/execution/tasks/recoverable",
        "/v1/execution/stats",
    ):
        assert client.get(endpoint).status_code == 401
