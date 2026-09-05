from elara.bootstrap import (
    BootstrapResult,
    BootstrapStage,
    BootstrapState,
    BootstrapStateManager,
)


def test_state_manager_creates_ready_state():
    result = BootstrapResult(
        stage=BootstrapStage.READY,
        success=True,
    )

    manager = BootstrapStateManager()

    state = manager.from_result(result)

    assert isinstance(state, BootstrapState)
    assert state.stage == "ready"
    assert state.success is True
    assert state.ready_for_command is True
    assert state.error is None


def test_state_manager_persists_and_loads(tmp_path):
    result = BootstrapResult(
        stage=BootstrapStage.READY,
        success=True,
    )

    manager = BootstrapStateManager(
        tmp_path / "bootstrap_state.json"
    )

    state = manager.from_result(result)
    path = manager.save(state)

    assert path.exists()
    assert manager.is_ready() is True

    loaded = manager.load()

    assert loaded == state
    assert loaded.ready_for_command is True


def test_failed_state_is_not_ready(tmp_path):
    result = BootstrapResult(
        stage=BootstrapStage.SELF_TEST,
        success=False,
        error="Self-test failed",
    )

    manager = BootstrapStateManager(
        tmp_path / "bootstrap_state.json"
    )

    state = manager.from_result(result)
    manager.save(state)

    assert state.ready_for_command is False
    assert manager.is_ready() is False
    assert manager.load().error == "Self-test failed"
