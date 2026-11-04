from elara.bootstrap import (
    BootstrapOrchestrator,
    BootstrapStage,
)


def test_bootstrap_orchestrator_stops_before_install_by_default():
    from elara.bootstrap.installer import ModelInventory

    orchestrator = BootstrapOrchestrator(
        dependency_requirements={}
    )
    # Mock discover_models to return empty inventory so the orchestrator
    # stops at MODEL_INSTALLATION (model not installed, install_model=False)
    orchestrator.model_installer.discover_models = lambda: ModelInventory(
        ollama_available=True,
        models=(),
    )

    result = orchestrator.run()

    assert result.success is False
    assert result.stage == BootstrapStage.MODEL_INSTALLATION
    assert result.model is not None
    assert result.model_status is not None
    assert result.model_status.installed is False


def test_bootstrap_orchestrator_dependency_gate():
    orchestrator = BootstrapOrchestrator(
        dependency_requirements={
            "package_that_does_not_exist_elara": "required"
        }
    )

    result = orchestrator.run()

    assert result.success is False
    assert result.stage == BootstrapStage.DEPENDENCIES
    assert result.dependencies
    assert result.error == "Required dependencies are missing"


def test_bootstrap_orchestrator_result_is_safe_on_failure():
    orchestrator = BootstrapOrchestrator(
        dependency_requirements={
            "another_missing_elara_package": "required"
        }
    )

    result = orchestrator.run()

    assert result.success is False
    assert result.stage != BootstrapStage.READY
    assert result.error
