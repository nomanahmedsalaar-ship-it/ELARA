from elara.bootstrap import (
    BootstrapController,
    BootstrapStage,
    BootstrapResult,
    BootstrapState,
    BootstrapStateManager,
)


def test_controller_persists_failed_bootstrap(tmp_path):
    controller = BootstrapController(
        dependency_requirements={
            "missing_elara_controller_dependency": "required"
        },
        state_path=tmp_path / "bootstrap_state.json",
    )

    run = controller.run()

    assert run.result.success is False
    assert run.result.stage == BootstrapStage.DEPENDENCIES
    assert run.state.success is False
    assert run.state.ready_for_command is False
    assert controller.is_ready() is False


def test_controller_exposes_persistent_state(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    controller = BootstrapController(
        dependency_requirements={
            "missing_elara_controller_dependency": "required"
        },
        state_path=state_path,
    )

    controller.run()

    assert state_path.exists()
    assert controller.is_ready() is False

def test_controller_preserves_previous_checkpoint(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    class FakeOrchestrator:
        def run(self, **kwargs):
            from elara.bootstrap import BootstrapResult, BootstrapStage

            return BootstrapResult(
                stage=BootstrapStage.HARDWARE,
                success=True,
            )

    controller = BootstrapController.__new__(
        BootstrapController
    )

    controller.orchestrator = FakeOrchestrator()
    controller.state_manager = BootstrapStateManager(state_path)

    previous = BootstrapState(
        stage="environment",
        success=True,
        ready_for_command=False,
        completed_stages=("environment",),
        started_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:01:00+00:00",
    )

    controller.state_manager.save(previous)

    run = controller.run()

    assert run.state.completed_stages == (
        "environment",
        "hardware",
    )
    assert run.state.started_at == previous.started_at


def test_controller_does_not_treat_checkpoint_callback_as_completion(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    class FakeOrchestrator:
        def run(self, **kwargs):
            callback = kwargs.get("checkpoint_callback")

            if callback:
                callback(BootstrapStage.ENVIRONMENT)
                callback(BootstrapStage.HARDWARE)

            return BootstrapResult(
                stage=BootstrapStage.HARDWARE,
                success=True,
            )

    controller = BootstrapController.__new__(
        BootstrapController
    )

    controller.orchestrator = FakeOrchestrator()
    controller.state_manager = BootstrapStateManager(state_path)

    run = controller.run()

    assert run.state.completed_stages == ("hardware",)

def test_controller_does_not_persist_reached_stages_when_bootstrap_fails(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    class FakeOrchestrator:
        def run(self, **kwargs):
            callback = kwargs.get("checkpoint_callback")

            if callback:
                callback(BootstrapStage.ENVIRONMENT)
                callback(BootstrapStage.HARDWARE)
                callback(BootstrapStage.DEPENDENCIES)

            return BootstrapResult(
                stage=BootstrapStage.MODEL_INSTALLATION,
                success=False,
                error="Model installation failed",
            )

    controller = BootstrapController.__new__(
        BootstrapController
    )

    controller.orchestrator = FakeOrchestrator()
    controller.state_manager = BootstrapStateManager(state_path)

    run = controller.run()

    assert run.result.success is False
    assert run.state.success is False
    assert run.state.ready_for_command is False
    assert run.state.completed_stages == ()
    assert run.state.stage == "model_installation"
    assert run.state.error == "Model installation failed"

def test_controller_passes_resume_stage_to_orchestrator(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"

    controller = BootstrapController(
        state_path=str(state_path),
    )

    captured = {}

    def fake_run(**kwargs):
        captured.update(kwargs)

        from elara.bootstrap.bootstrap import BootstrapResult, BootstrapStage

        return BootstrapResult(
            stage=BootstrapStage.MODEL_INSTALLATION,
            success=False,
            error="test",
        )

    controller.orchestrator.run = fake_run

    controller.run(
        install_model=True,
        resume_stage="model_selection",
    )

    assert captured["resume_stage"] == "model_selection"
