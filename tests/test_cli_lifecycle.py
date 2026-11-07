"""Tests for the ELARA server CLI lifecycle (start / stop / restart)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from elara.cli import lifecycle

SLEEP_COMMAND = [sys.executable, "-c", "import time; time.sleep(30)"]


def _sleep_command(seconds: int = 30) -> list[str]:
    return [sys.executable, "-c", f"import time; time.sleep({seconds})"]


def test_start_creates_pid_file_and_starts_server(tmp_path):
    pid_file = tmp_path / "server.pid"
    log_dir = tmp_path / "logs"

    server = lifecycle.Server(
        command=_sleep_command(),
        pid_file=pid_file,
        log_dir=log_dir,
    ).start()

    assert server.pid == int(pid_file.read_text(encoding="ascii").strip())
    assert pid_file.exists()
    assert server.running

    time.sleep(0.2)
    assert server.running

    server.stop()

    assert pid_file.exists() is False
    assert not server.running


def test_stop_stops_running_process(tmp_path):
    pid_file = tmp_path / "server.pid"
    log_dir = tmp_path / "logs"

    server = lifecycle.Server(
        command=_sleep_command(),
        pid_file=pid_file,
        log_dir=log_dir,
    ).start()

    assert server.running
    return_code = server.stop()

    assert pid_file.exists() is False
    assert not server.running
    assert return_code is not None


def test_stop_not_running_is_rejected(tmp_path):
    missing_pid_file = tmp_path / "missing.pid"

    with pytest.raises(lifecycle.ServerNotRunning, match="not running"):
        lifecycle.Server(pid_file=missing_pid_file).stop()

    # A second request is still rejected.
    with pytest.raises(lifecycle.ServerNotRunning, match="not running"):
        lifecycle.Server(pid_file=missing_pid_file).stop()


def test_double_start_is_rejected(tmp_path):
    pid_file = tmp_path / "server.pid"
    log_dir = tmp_path / "logs"

    first = lifecycle.Server(
        command=_sleep_command(),
        pid_file=pid_file,
        log_dir=log_dir,
    ).start()

    assert first.running
    assert int(pid_file.read_text(encoding="ascii").strip()) == first.pid

    with pytest.raises(lifecycle.ServerAlreadyRunning, match="already running"):
        lifecycle.Server(
            command=_sleep_command(),
            pid_file=pid_file,
            log_dir=log_dir,
        ).start()

    # The original process is unchanged and still running.
    assert first.running
    assert pid_file.read_text(encoding="ascii").strip() == str(first.pid)


def test_restart_stops_and_starts_a_new_process(tmp_path):
    pid_file = tmp_path / "server.pid"
    log_dir = tmp_path / "logs"

    lifecycle.Server(
        command=_sleep_command(),
        pid_file=pid_file,
        log_dir=log_dir,
    ).start()

    restarted = lifecycle.Server(
        command=_sleep_command(),
        pid_file=pid_file,
        log_dir=log_dir,
    ).restart()

    assert not lifecycle.Server(pid_file=pid_file).running
    assert restarted.running
    assert int(pid_file.read_text(encoding="ascii").strip()) == restarted.pid

    restarted.stop()
    assert not restarted.running
    assert pid_file.exists() is False
