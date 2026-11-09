
import os
os.environ["ELARA_JWT_SECRET"] = "probe-secret"
import sys
sys.path.insert(0, "src")
from elara.api import auth_routes
from fastapi import FastAPI
from fastapi.testclient import TestClient

app = FastAPI()
auth_routes.register_routes(app)

def test_pattern_a_context():
    with TestClient(app) as c:
        r = c.post("/v1/auth/register", json={"email":"x@y.z","password":"Str0ng!Passw0rd","role":"viewer"})
    assert r.status_code == 201

def test_pattern_b_nocontext():
    c = TestClient(app)
    r = c.post("/v1/auth/register", json={"email":"x2@y2.z","password":"Str0ng!Passw0rd","role":"viewer"})
    assert r.status_code == 201

def test_pattern_c_called_twice():
    c = TestClient(app)
    r1 = c.post("/v1/auth/register", json={"email":"x3@y3.z","password":"Str0ng!Passw0rd","role":"viewer"})
    r2 = c.post("/v1/auth/register", json={"email":"x4@y4.z","password":"Str0ng!Passw0rd","role":"viewer"})
    assert r1.status_code == 201
    assert r2.status_code == 201
