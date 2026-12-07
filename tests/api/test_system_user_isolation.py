"""System endpoint account-isolation regressions."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from elara.api import auth_routes, system_routes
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



from elara.api.server import app


def test_system_alerts_are_scoped_to_authenticated_user_core(monkeypatch, tmp_path):
    monkeypatch.setenv("ELARA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth_routes, "_users_loaded", False)
    monkeypatch.setattr(auth_routes, "_users", {})
    _activate_test_user("alerts-a@example.test", "reader")
    _activate_test_user("alerts-b@example.test", "reader")
    def core_for(user_id):
        return SimpleNamespace(
            monitoring=SimpleNamespace(
                alerts=[
                    SimpleNamespace(
                        level="info",
                        message=f"private alert for {user_id}",
                        timestamp="2026-12-05T00:00:00Z",
                        source="test",
                    )
                ]
            )
        )

    monkeypatch.setattr(system_routes, "_get_core", core_for)
    client = TestClient(app)
    token_a = auth_routes._create_access_token("alerts-a@example.test", "reader")
    token_b = auth_routes._create_access_token("alerts-b@example.test", "reader")

    response_a = client.get(
        "/v1/system/alerts",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    response_b = client.get(
        "/v1/system/alerts",
        headers={"Authorization": f"Bearer {token_b}"},
    )

    assert response_a.status_code == response_b.status_code == 200
    assert response_a.json()["alerts"][0]["message"] == "private alert for alerts-a@example.test"
    assert response_b.json()["alerts"][0]["message"] == "private alert for alerts-b@example.test"
    assert "alerts-b@example.test" not in response_a.text
    assert "alerts-a@example.test" not in response_b.text


def test_system_alerts_reject_unauthenticated_requests():
    client = TestClient(app)
    assert client.get("/v1/system/alerts").status_code == 401
