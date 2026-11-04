from fastapi.testclient import TestClient

from elara.bootstrap.status_api import create_bootstrap_status_router


def test_status_api_ready(tmp_path):
    state = tmp_path / "bootstrap_state.json"
    state.write_text(
        '{"stage":"ready","success":true,"ready_for_command":true}',
        encoding="utf-8",
    )

    router = create_bootstrap_status_router(state)
    app = router.app
    client = TestClient(app)

    response = client.get("/bootstrap/status")

    assert response.status_code == 200
    data = response.json()

    assert data["stage"] == "ready"
    assert data["success"] is True
    assert data["ready_for_command"] is True
    assert data["needs_recovery"] is False


def test_status_api_missing_state(tmp_path):
    state = tmp_path / "missing.json"

    router = create_bootstrap_status_router(state)
    client = TestClient(router.app)

    response = client.get("/bootstrap/status")

    assert response.status_code == 200
    data = response.json()

    assert data["stage"] == "not_started"
    assert data["ready_for_command"] is False
    assert data["needs_recovery"] is False
