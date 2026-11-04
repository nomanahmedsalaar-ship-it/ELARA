from elara.bootstrap import (
    BootstrapOrchestrator,
    BootstrapStage,
    BootstrapStateManager,
)
from elara.bootstrap.installer import ModelStatus
from elara.bootstrap.pairing import DeviceRegistration


def test_orchestrator_reports_stage_checkpoints():
    from elara.bootstrap.installer import ModelInventory

    checkpoints = []

    orchestrator = BootstrapOrchestrator(
        dependency_requirements={}
    )
    orchestrator.checkpoint_callback = (
        lambda stage: checkpoints.append(stage)
    )
    # Mock discover_models to return empty inventory so the orchestrator
    # stops at MODEL_INSTALLATION (model not installed, install_model=False)
    orchestrator.model_installer.discover_models = lambda: ModelInventory(
        ollama_available=True,
        models=(),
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
    from elara.bootstrap.installer import ModelInventory

    checkpoints = []

    orchestrator = BootstrapOrchestrator(
        dependency_requirements={}
    )
    # Mock discover_models to return empty inventory so the orchestrator
    # stops at MODEL_INSTALLATION (model not installed, install_model=False)
    orchestrator.model_installer.discover_models = lambda: ModelInventory(
        ollama_available=True,
        models=(),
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
    from elara.bootstrap.installer import ModelInventory

    checkpoints = []

    orchestrator = BootstrapOrchestrator(
        dependency_requirements={}
    )
    # Mock discover_models to return empty inventory so the orchestrator
    # stops at MODEL_INSTALLATION (model not installed, install_model=False)
    orchestrator.model_installer.discover_models = lambda: ModelInventory(
        ollama_available=True,
        models=(),
    )

    result = orchestrator.run(
        install_model=False,
        resume_stage=BootstrapStage.PAIRING.value,
        checkpoint_callback=lambda stage: checkpoints.append(stage),
    )

    assert result.stage == BootstrapStage.MODEL_INSTALLATION
    assert checkpoints == []


def test_orchestrator_persists_failed_current_stage_without_completion(tmp_path):
    from elara.bootstrap.installer import ModelInventory

    state_path = tmp_path / "bootstrap_state.json"
    orchestrator = BootstrapOrchestrator(dependency_requirements={})
    orchestrator.state_manager = BootstrapStateManager(state_path)
    # Mock discover_models to return empty inventory so the orchestrator
    # stops at MODEL_INSTALLATION (model not installed, install_model=False)
    orchestrator.model_installer.discover_models = lambda: ModelInventory(
        ollama_available=True,
        models=(),
    )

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


def test_recovery_model_stage_reuses_model_after_interrupted_install(tmp_path):
    state_path = tmp_path / "bootstrap_state.json"
    manager = BootstrapStateManager(state_path)
    state = manager.create_checkpoint()
    for stage in (
        BootstrapStage.ENVIRONMENT,
        BootstrapStage.HARDWARE,
        BootstrapStage.DEPENDENCIES,
        BootstrapStage.MODEL_SELECTION,
    ):
        state = manager.complete_stage(stage, previous=state)
    manager.record_stage(BootstrapStage.MODEL_INSTALLATION, previous=state)

    class InstalledAfterRestart:
        ollama_url = "http://127.0.0.1:11434"
        magnitude_url = "http://127.0.0.1:11435"

        def __init__(self):
            self.install_calls = 0

        def discover_models(self):
            from elara.bootstrap import ModelInventory

            return ModelInventory(True, ("qwen2.5:1.5b",))

        def check(self, model):
            return ModelStatus(model.model_name, True, True)

        def install(self, model):
            self.install_calls += 1
            raise AssertionError("installed model must not be downloaded again")

    orchestrator = BootstrapOrchestrator(dependency_requirements={})
    orchestrator.state_manager = manager
    installer = InstalledAfterRestart()
    orchestrator.model_installer = installer

    result = orchestrator.run(resume_stage="model_installation")

    assert result.success is True
    assert installer.install_calls == 0
    assert manager.load().ready_for_command is True


def test_failed_model_installation_leaves_stage_incomplete(tmp_path):
    class FailingInstaller:
        ollama_url = "http://127.0.0.1:11434"

        def discover_models(self):
            from elara.bootstrap import ModelInventory

            return ModelInventory(True)

        def check(self, model):
            return ModelStatus(model.model_name, True, False)

        def install(self, model):
            return ModelStatus(model.model_name, True, False, "pull failed")

    orchestrator = BootstrapOrchestrator(dependency_requirements={})
    orchestrator.state_manager = BootstrapStateManager(tmp_path / "state.json")
    orchestrator.model_installer = FailingInstaller()

    result = orchestrator.run(install_model=True)
    state = orchestrator.state_manager.load()

    assert result.stage == BootstrapStage.MODEL_INSTALLATION
    assert state.stage == "model_installation"
    assert "model_installation" not in state.completed_stages
    assert state.ready_for_command is False
