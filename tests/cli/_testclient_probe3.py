
import os
os.environ["ELARA_JWT_SECRET"] = "probe-secret"
import sys
sys.path.insert(0, "src")
from elara.api.auth_routes import _users_lock, _hash_password, _users
from elara.api import auth_routes
from fastapi import FastAPI
from fastapi.testclient import TestClient

import pytest
@pytest.fixture()
def app():
    app = FastAPI()
    auth_routes.register_routes(app)
    return app

def test_probe(app):
    with _users_lock:
        _users["admin@elara.local"] = {
            "email":"admin@elara.local","password":_hash_password("admin123"),
            "role":"admin","name":"Admin","created_at":"x",
            "password_change_required":True,"migrated_from_default":True}
    client = TestClient(app)
    response = client.post("/v1/auth/login", json={"email":"admin@elara.local","password":"admin123"})
    print("STATUS:", response.status_code)
    assert response.status_code == 403
