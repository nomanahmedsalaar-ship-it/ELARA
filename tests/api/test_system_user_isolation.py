"""System endpoint account-isolation regressions."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from elara.api import auth_routes, system_routes
from elara.api.server import app


def test_system_alerts_are_scoped_to_authenticated_user_core(monkeypatch):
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
