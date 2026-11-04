import json

from elara.bootstrap.status import BootstrapStatusService


def test_status_when_state_missing(tmp_path):
    service = BootstrapStatusService(
        tmp_path / "bootstrap_state.json"
    )

    status = service.get_status()

    assert status.exists is False
    assert status.stage == "not_started"
    assert status.ready_for_command is False


def test_status_when_ready(tmp_path):
    path = tmp_path / "bootstrap_state.json"

    path.write_text(
        json.dumps({
            "stage": "ready",
            "success": True,
            "ready_for_command": True,
        }),
        encoding="utf-8",
    )

    status = BootstrapStatusService(path).get_status()

    assert status.exists is True
    assert status.stage == "ready"
    assert status.success is True
    assert status.ready_for_command is True
    assert status.error is None


def test_failed_state_requires_recovery(tmp_path):
    path = tmp_path / "bootstrap_state.json"

    path.write_text(
        json.dumps({
            "stage": "failed",
            "success": False,
            "ready_for_command": False,
            "error": "dependency missing",
        }),
        encoding="utf-8",
    )

    service = BootstrapStatusService(path)

    assert service.needs_recovery() is True


def test_corrupted_state_requires_recovery(tmp_path):
    path = tmp_path / "bootstrap_state.json"
    path.write_text("{invalid-json", encoding="utf-8")

    service = BootstrapStatusService(path)

    status = service.get_status()

    assert status.stage == "corrupted"
    assert status.ready_for_command is False
    assert service.needs_recovery() is True
