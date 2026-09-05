from elara.bootstrap import (
    BootstrapController,
    BootstrapStage,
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
