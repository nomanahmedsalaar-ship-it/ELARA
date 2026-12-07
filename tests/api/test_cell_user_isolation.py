"""Bio-cell API account isolation regressions."""

from fastapi.testclient import TestClient

from elara.api import auth_routes, cell_routes
from elara.api.server import app


def _activate_user(email: str) -> None:
    auth_routes._get_or_create_google_user(email, email.split("@")[0])
    connection = auth_routes._connect_users_db()
    try:
        connection.execute(
            "UPDATE users SET role='reader', account_status='approved' WHERE email=? COLLATE NOCASE",
            (email,),
        )
        connection.commit()
    finally:
        connection.close()
    with auth_routes._users_lock:
        auth_routes._users[email]["role"] = "reader"
        auth_routes._users[email]["account_status"] = "approved"


def test_cell_endpoints_are_scoped_to_authenticated_account(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    monkeypatch.setattr(cell_routes, "_account_colonies", {})
    _activate_user("cells-a@example.test")
    _activate_user("cells-b@example.test")

    client = TestClient(app)
    token_a = auth_routes._create_access_token("cells-a@example.test", "reader")
    token_b = auth_routes._create_access_token("cells-b@example.test", "reader")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    response_a = client.get("/v1/cells", headers=headers_a)
    response_b = client.get("/v1/cells", headers=headers_b)
    assert response_a.status_code == response_b.status_code == 200
    ids_a = {cell["id"] for cell in response_a.json()["cells"]}
    ids_b = {cell["id"] for cell in response_b.json()["cells"]}
    assert ids_a and ids_b and ids_a.isdisjoint(ids_b)

    private_cell_id = next(iter(ids_a))
    assert client.get(f"/v1/cells/{private_cell_id}", headers=headers_a).status_code == 200
    assert client.get(f"/v1/cells/{private_cell_id}", headers=headers_b).status_code == 404

    scores_a = client.get("/v1/cells/health-scores", headers=headers_a)
    scores_b = client.get("/v1/cells/health-scores", headers=headers_b)
    assert scores_a.status_code == scores_b.status_code == 200
    assert set(scores_a.json()["scores"]) == ids_a
    assert set(scores_b.json()["scores"]) == ids_b

    energy_a = client.get("/v1/cells/energy-history", headers=headers_a)
    energy_b = client.get("/v1/cells/energy-history", headers=headers_b)
    assert energy_a.status_code == energy_b.status_code == 200
    assert {point["cell_id"] for point in energy_a.json()["points"]} == ids_a
    assert {point["cell_id"] for point in energy_b.json()["points"]} == ids_b


def test_cell_endpoints_reject_unauthenticated_requests():
    client = TestClient(app)
    assert client.get("/v1/cells").status_code == 401
    assert client.get("/v1/cells/health-scores").status_code == 401
    assert client.get("/v1/cells/energy-history").status_code == 401
