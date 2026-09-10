from elara.bootstrap import (
    BootstrapOrchestrator,
    BootstrapStage,
)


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
