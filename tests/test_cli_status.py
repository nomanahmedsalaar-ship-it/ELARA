"""Tests for platform-aware CLI status reporting."""

from argparse import Namespace

from elara.cli.commands import status_cmd


def test_server_status_uses_configured_host_and_port(monkeypatch):
    monkeypatch.setattr(status_cmd.lifecycle, "read_pid_file", lambda: 4321)
    monkeypatch.setattr(status_cmd.lifecycle, "is_server_running", lambda pid: pid == 4321)
    monkeypatch.setattr(status_cmd.os, "name", "nt")
    monkeypatch.setenv("ELARA_HOST", "0.0.0.0")
    monkeypatch.setenv("ELARA_PORT", "8123")

    status = status_cmd._get_server_status()

    assert status == {
        "running": True,
        "pid": 4321,
        "uptime": "unknown",
        "host": "0.0.0.0",
        "port": 8123,
    }


def test_server_status_handles_invalid_port(monkeypatch):
    monkeypatch.setattr(status_cmd.lifecycle, "read_pid_file", lambda: None)
    monkeypatch.setenv("ELARA_PORT", "invalid")

    status = status_cmd._get_server_status()

    assert status["running"] is False
    assert status["port"] == int(status_cmd.lifecycle.DEFAULT_PORT)


def test_database_status_uses_elara_data_dir_and_real_database_names(
    tmp_path, monkeypatch
):
    (tmp_path / "auth_users.db").write_bytes(b"auth")
    (tmp_path / "tasks.db").write_bytes(b"tasks")
    monkeypatch.setattr(status_cmd, "get_data_dir", lambda: tmp_path)

    status = status_cmd._get_database_status()

    assert status["status"] == "ok"
    assert status["path"] == str(tmp_path)
    assert status["databases"]["auth_users.db"]["status"] == "ok"
    assert status["databases"]["tasks.db"]["status"] == "ok"
    assert status["databases"]["sessions.db"]["status"] == "not_initialized"
    assert status["size_mb"] == 0.0


def test_database_status_reports_not_initialized_without_creating_files(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(status_cmd, "get_data_dir", lambda: tmp_path)

    status = status_cmd._get_database_status()

    assert status["status"] == "not_initialized"
    assert list(tmp_path.iterdir()) == []
