from elara.bootstrap import (
    BootstrapOrchestrator,
    BootstrapStage,
    BootstrapStateManager,
)
from elara.bootstrap.installer import ModelStatus
from elara.bootstrap.pairing import DeviceRegistration


def test_orchestrator_reports_stage_checkpoints():
    checkpoints = []

    orchestrator = BootstrapOrchestrator(
        dependency_requirements={}
    )

    orchestrator.checkpoint_callback = (
        lambda stage: checkpoints.append(stage)
    )

    result = orchestrator.run(
        install_model=False
    )

    assert result.stage == BootstrapStage.MODEL_INSTALLATION
    assert checkpoints[:4] == [
        BootstrapStage.ENVIRONMENT,
        BootstrapStage.HARDWARE,
        BootstrapStage.DEPENDENCIES,
        BootstrapStage.MODEL_SELECTION,
    ]


def test_orchestrator_resume_starts_at_requested_stage():
    checkpoints = []

    orchestrator = BootstrapOrchestrator(
        dependency_requirements={}
    )

    result = orchestrator.run(
        install_model=False,
        resume_stage=BootstrapStage.MODEL_SELECTION.value,
        checkpoint_callback=lambda stage: checkpoints.append(stage),
    )

    assert result.stage == BootstrapStage.MODEL_INSTALLATION
    assert checkpoints == [
        BootstrapStage.MODEL_SELECTION,
        BootstrapStage.MODEL_INSTALLATION,
    ]


def test_orchestrator_reports_pairing_checkpoint():
    checkpoints = []

    orchestrator = BootstrapOrchestrator(
        dependency_requirements={}
    )

    result = orchestrator.run(
        install_model=False,
        resume_stage=BootstrapStage.PAIRING.value,
        checkpoint_callback=lambda stage: checkpoints.append(stage),
    )

    assert result.stage == BootstrapStage.MODEL_INSTALLATION
    assert checkpoints == []


def test_orchestrator_persists_failed_current_stage_without_completion(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"
    orchestrator = BootstrapOrchestrator(dependency_requirements={})
    orchestrator.state_manager = BootstrapStateManager(state_path)

    result = orchestrator.run(install_model=False)
    state = orchestrator.state_manager.load()

    assert result.stage == BootstrapStage.MODEL_INSTALLATION
    assert state.stage == "model_installation"
    assert "model_installation" not in state.completed_stages
    assert state.completed_stages == (
        "environment",
        "hardware",
        "dependencies",
        "model_selection",
    )


def test_orchestrator_persists_ready_state_without_pairing_token(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"
    token = "pairing-token-must-not-be-persisted"
    orchestrator = BootstrapOrchestrator(dependency_requirements={})
    orchestrator.state_manager = BootstrapStateManager(state_path)
    orchestrator.model_installer.check = lambda model: ModelStatus(
        model_name=model.model_name,
        ollama_available=True,
        installed=True,
    )
    orchestrator.device_pairing.register_device = lambda **kwargs: (
        DeviceRegistration(
            device_id="device",
            device_name=kwargs["device_name"],
            device_type=kwargs["device_type"],
            pairing_token_hash="hashed-token",
        ),
        token,
    )

    result = orchestrator.run()
    state = orchestrator.state_manager.load()

    assert result.stage == BootstrapStage.READY
    assert state.ready_for_command is True
    assert state.completed_stages[-2:] == ("pairing", "ready")
    assert token not in state_path.read_text(encoding="utf-8")
