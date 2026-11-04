import json

from elara.bootstrap.recovery import BootstrapRecovery
from elara.bootstrap.state import BootstrapState, BootstrapStateManager


class FakeState:
    ready_for_command = True


class FakeResult:
    error = None


class FakeRun:
    state = FakeState()
    result = FakeResult()


class FakeController:
    def __init__(self, state_path):
        self.called = False
        self.state_path = state_path

    def run(self, **kwargs):
        self.called = True

        self.state_path.write_text(
            json.dumps({
                "stage": "ready",
                "success": True,
                "ready_for_command": True,
            }),
            encoding="utf-8",
        )

        return FakeRun()


def test_recovery_reruns_bootstrap(tmp_path):
    path = tmp_path / "bootstrap_state.json"
    path.write_text(
        json.dumps({
            "stage": "failed",
            "success": False,
            "ready_for_command": False,
        }),
        encoding="utf-8",
    )

    controller = FakeController(path)
    recovery = BootstrapRecovery(controller, path)

    result = recovery.recover()

    assert result.recovered is True
    assert controller.called is True
    assert path.exists()
    assert path.with_suffix(".json.recovery").exists()


def test_recovery_not_needed(tmp_path):
    path = tmp_path / "bootstrap_state.json"
    path.write_text(
        json.dumps({
            "stage": "ready",
            "success": True,
            "ready_for_command": True,
        }),
        encoding="utf-8",
    )

    controller = FakeController(path)
    recovery = BootstrapRecovery(controller, path)

    result = recovery.recover()

    assert result.recovered is False
    assert controller.called is False
    assert result.error == "Recovery is not required."


def test_recovery_handles_corrupt_state(tmp_path):
    path = tmp_path / "bootstrap_state.json"
    path.write_text("{broken", encoding="utf-8")

    controller = FakeController(path)
    recovery = BootstrapRecovery(controller, path)

    result = recovery.recover()

    assert result.recovered is True
    assert controller.called is True
    assert path.exists()


def test_recovery_resumes_from_first_incomplete_stage(tmp_path):
    path = tmp_path / "bootstrap_state.json"
    BootstrapStateManager(path).save(
        BootstrapState(
            stage="dependencies",
            success=True,
            ready_for_command=False,
            completed_stages=(
                "environment",
                "hardware",
                "dependencies",
            ),
        )
    )

    class RecordingController(FakeController):
        def run(self, **kwargs):
            self.kwargs = kwargs
            return super().run(**kwargs)

    controller = RecordingController(path)
    result = BootstrapRecovery(controller, path).recover()

    assert result.recovered is True
    assert controller.kwargs["resume_stage"] == "model_selection"
    assert path.with_suffix(".json.recovery").exists()
