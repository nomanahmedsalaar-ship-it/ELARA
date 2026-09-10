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

def test_state_manager_preserves_completed_stages(tmp_path):
    manager = BootstrapStateManager(
        tmp_path / "bootstrap_state.json"
    )

    first = BootstrapResult(
        stage=BootstrapStage.ENVIRONMENT,
        success=True,
    )

    first_state = manager.from_result(first)
    manager.save(first_state)

    second = BootstrapResult(
        stage=BootstrapStage.HARDWARE,
        success=True,
    )

    second_state = manager.from_result(
        second,
        previous=first_state,
    )

    assert second_state.completed_stages == (
        "environment",
        "hardware",
    )
    assert second_state.started_at == first_state.started_at
    assert second_state.updated_at is not None


def test_state_manager_preserves_recovery_count(tmp_path):
    manager = BootstrapStateManager(
        tmp_path / "bootstrap_state.json"
    )

    previous = BootstrapState(
        stage="self_test",
        success=False,
        ready_for_command=False,
        error="Self-test failed",
        completed_stages=("environment", "hardware"),
        started_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:01:00+00:00",
        recovery_count=3,
    )

    result = BootstrapResult(
        stage=BootstrapStage.SELF_TEST,
        success=False,
        error="Self-test failed again",
    )

    state = manager.from_result(
        result,
        previous=previous,
    )

    assert state.recovery_count == 3
    assert state.completed_stages == (
        "environment",
        "hardware",
    )
    assert state.started_at == previous.started_at

def test_state_manager_creates_initial_checkpoint(tmp_path):
    manager = BootstrapStateManager(
        tmp_path / "bootstrap_state.json"
    )

    state = manager.create_checkpoint()

    assert state.stage == "not_started"
    assert state.success is False
    assert state.ready_for_command is False
    assert state.completed_stages == ()
    assert state.recovery_count == 0
    assert state.started_at is not None
    assert state.updated_at is not None


def test_state_manager_detects_completed_stage(tmp_path):
    manager = BootstrapStateManager(
        tmp_path / "bootstrap_state.json"
    )

    state = BootstrapState(
        stage="hardware",
        success=True,
        ready_for_command=False,
        completed_stages=("environment", "hardware"),
    )

    assert manager.is_stage_completed(
        state,
        BootstrapStage.ENVIRONMENT,
    ) is True

    assert manager.is_stage_completed(
        state,
        BootstrapStage.DEPENDENCIES,
    ) is False


def test_state_manager_finds_next_incomplete_stage(tmp_path):
    manager = BootstrapStateManager(
        tmp_path / "bootstrap_state.json"
    )

    state = BootstrapState(
        stage="hardware",
        success=True,
        ready_for_command=False,
        completed_stages=("environment", "hardware"),
    )

    assert manager.next_stage(state) == BootstrapStage.DEPENDENCIES
