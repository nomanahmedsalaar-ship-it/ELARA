import json

from elara.bootstrap.manager import BootstrapManager


def test_needs_bootstrap_when_state_missing(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    manager = BootstrapManager(
        controller=None,
        state_path=str(state_path),
    )

    assert manager.needs_bootstrap() is True


def test_needs_bootstrap_when_not_ready(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    state_path.write_text(
        json.dumps({
            "stage": "failed",
            "success": False,
            "ready_for_command": False,
        }),
        encoding="utf-8",
    )

    manager = BootstrapManager(
        controller=None,
        state_path=str(state_path),
    )

    assert manager.needs_bootstrap() is True


def test_does_not_bootstrap_when_ready(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    state_path.write_text(
        json.dumps({
            "stage": "ready",
            "success": True,
            "ready_for_command": True,
        }),
        encoding="utf-8",
    )

    class FakeController:
        def run(self, **kwargs):
            raise AssertionError("Bootstrap should not run")

    manager = BootstrapManager(
        controller=FakeController(),
        state_path=str(state_path),
    )

    assert manager.needs_bootstrap() is False
    assert manager.ensure_ready() is None


def test_bootstraps_when_needed(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    class FakeController:
        def __init__(self):
            self.called = False
            self.kwargs = None

        def run(self, **kwargs):
            self.called = True
            self.kwargs = kwargs
            return "BOOTSTRAP_RESULT"

    controller = FakeController()

    manager = BootstrapManager(
        controller=controller,
        state_path=str(state_path),
    )

    result = manager.ensure_ready(
        device_name="Test Phone",
        device_type="android",
        install_model=True,
    )

    assert result == "BOOTSTRAP_RESULT"
    assert controller.called is True
    assert controller.kwargs == {
        "device_name": "Test Phone",
        "device_type": "android",
        "install_model": True,
    }

def test_manager_resumes_from_saved_checkpoint(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    from elara.bootstrap.manager import BootstrapManager
    from elara.bootstrap.state import (
        BootstrapState,
        BootstrapStateManager,
    )

    state_manager = BootstrapStateManager(state_path)

    checkpoint = BootstrapState(
        stage="dependencies",
        success=True,
        ready_for_command=False,
        completed_stages=(
            "environment",
            "hardware",
            "dependencies",
        ),
        started_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:01:00+00:00",
    )

    state_manager.save(checkpoint)

    class FakeController:
        def __init__(self):
            self.called = False
            self.kwargs = None

        def is_ready(self):
            return False

        def run(self, **kwargs):
            self.called = True
            self.kwargs = kwargs
            return type(
                "Run",
                (),
                {
                    "state": type(
                        "State",
                        (),
                        {"ready_for_command": False},
                    )()
                },
            )()

    controller = FakeController()
    manager = BootstrapManager(
        controller=controller,
        state_path=state_path,
    )

    assert manager.needs_bootstrap() is True
    assert state_manager.next_stage(checkpoint).value == "model_selection"



def test_manager_passes_resume_stage_to_controller(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    from elara.bootstrap.manager import BootstrapManager
    from elara.bootstrap.state import (
        BootstrapState,
        BootstrapStateManager,
    )

    state_manager = BootstrapStateManager(state_path)

    state_manager.save(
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

    class FakeController:
        def __init__(self):
            self.kwargs = None

        def is_ready(self):
            return False

        def run(self, **kwargs):
            self.kwargs = kwargs
            return type(
                "Run",
                (),
                {
                    "state": type(
                        "State",
                        (),
                        {"ready_for_command": False},
                    )()
                },
            )()

    controller = FakeController()

    manager = BootstrapManager(
        controller=controller,
        state_path=state_path,
    )

    manager.ensure_ready()

    assert controller.kwargs["resume_stage"] == "model_selection"
