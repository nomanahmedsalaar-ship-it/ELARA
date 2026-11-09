
import os
os.environ["ELARA_JWT_SECRET"] = "probe-secret"
import sys
sys.path.insert(0, "src")
from fastapi import FastAPI
from fastapi.testclient import TestClient
from elara.api import auth_routes
from elara.api.auth_routes import _users, _users_lock, _hash_password

app = FastAPI()
auth_routes.register_routes(app)
with _users_lock:
    _users['admin@elara.local'] = {
        'email':'admin@elara.local','password':_hash_password('admin123'),
        'role':'admin','name':'Admin','created_at':'x',
        'password_change_required':True,'migrated_from_default':True}
c = TestClient(app)
r = c.post("/v1/auth/login", json={"email":"admin@elara.local","password":"admin123"})
print("RESULT:", r.status_code, repr(r.json()))
