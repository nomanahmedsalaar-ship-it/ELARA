"""Shared server-wide admin endpoints must not be available to members."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from elara.api import improvement_routes, skill_routes


def _identity(role):
    return {"sub": f"{role}@example.com", "role": role}


def test_skill_management_is_admin_only(tmp_path, monkeypatch):
    monkeypatch.setattr(skill_routes, "_SKILLS_DIR", str(tmp_path))
    monkeypatch.setattr(skill_routes, "get_current_user", lambda request: _identity("reader"))
    app = FastAPI()
    skill_routes.register_routes(app)
    client = TestClient(app)

    assert client.get("/v1/skills").status_code == 403
    assert client.post("/v1/skills/install", params={"name": "shared-tool"}).status_code == 403
    assert client.delete("/v1/skills/shared-tool").status_code == 403
    assert not (tmp_path / "shared-tool").exists()

    monkeypatch.setattr(skill_routes, "get_current_user", lambda request: _identity("admin"))
    # Installation mutates server state and must never be reachable through GET.
    assert client.get("/v1/skills/install", params={"name": "get-probe"}).status_code == 405
    assert not (tmp_path / "get-probe").exists()
    assert client.post("/v1/skills/install", params={"name": "shared-tool"}).status_code == 201
    assert client.get("/v1/skills").status_code == 200
    assert client.delete("/v1/skills/shared-tool").status_code == 200

    # Names must be a single safe path component on every supported OS.
    for bad_name in ("../outside", r"..\\..\\outside", "/tmp/outside"):
        assert client.post("/v1/skills/install", params={"name": bad_name}).status_code == 400
    assert client.delete("/v1/skills/../outside").status_code in {400, 404}
    assert not (tmp_path.parent / "outside").exists()

    # A directory symlink must not let an admin endpoint delete outside data.
    outside = tmp_path.parent / "outside-skill-data"
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")
    link = tmp_path / "linked-skill"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pass
    else:
        assert client.delete("/v1/skills/linked-skill").status_code == 400
        assert sentinel.read_text(encoding="utf-8") == "preserve"
        assert "linked-skill" not in {item["id"] for item in client.get("/v1/skills").json()["skills"]}


def test_shared_improvement_log_and_rollback_are_admin_only(monkeypatch):
    monkeypatch.setattr(improvement_routes, "_improvements", [])
    monkeypatch.setattr(improvement_routes, "_rollback_stack", [])
    monkeypatch.setattr(improvement_routes, "get_current_user", lambda request: _identity("reader"))
    app = FastAPI()
    improvement_routes.register_routes(app)
    client = TestClient(app)

    assert client.get("/v1/improvements/recent").status_code == 403
    assert client.post("/v1/improvements/review", params={"description": "member attempt"}).status_code == 403
    assert client.post("/v1/improvements/rollback").status_code == 403
    assert improvement_routes._improvements == []

    monkeypatch.setattr(improvement_routes, "get_current_user", lambda request: _identity("admin"))
    assert client.post("/v1/improvements/review", params={"description": "admin entry"}).status_code == 201
    assert client.get("/v1/improvements/recent").status_code == 200
    assert client.post("/v1/improvements/rollback").status_code == 200
