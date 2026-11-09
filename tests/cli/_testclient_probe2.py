
import os
os.environ["ELARA_JWT_SECRET"] = "probe-secret"
import sys
sys.path.insert(0, "src")
from elara.api import auth_routes
from fastapi import FastAPI
from fastapi.testclient import TestClient

@pytest.fixture()
def app():
    app = FastAPI()
    auth_routes.register_routes(app)
    return app

def test_a7_like(app):
    # legacy default admin flagged by the migration script
    with app._users_lock:
        app._users["admin@elara.local"] = {
            "email":"admin@elara.local","password":auth_routes._hash_password("admin123"),
            "role":"admin","name":"Admin","created_at":"x",
            "password_change_required":True,"migrated_from_default":True}
    client = TestClient(app)
    response = client.post("/v1/auth/login", json={"email":"admin@elara.local","password":"admin123"})
    print("STATUS:", response.status_code)
    assert response.status_code == 403
