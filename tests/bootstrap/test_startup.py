from elara.bootstrap.startup import BootstrapStartup


def test_start_skips_bootstrap_when_already_ready():
    class FakeManager:
        def needs_bootstrap(self):
            return False

        def ensure_ready(self, **kwargs):
            raise AssertionError("Bootstrap should not run")

    result = BootstrapStartup(FakeManager()).start()

    assert result.ready is True
    assert result.bootstrapped is False
    assert result.bootstrap_run is None


def test_start_runs_bootstrap_when_needed():
    class FakeState:
        ready_for_command = True

    class FakeRun:
        state = FakeState()

    class FakeManager:
        def needs_bootstrap(self):
            return True

        def ensure_ready(self, **kwargs):
            assert kwargs["device_type"] == "android"
            assert kwargs["install_model"] is True
            return FakeRun()

    result = BootstrapStartup(FakeManager()).start(
        device_type="android",
        install_model=True,
    )

    assert result.ready is True
    assert result.bootstrapped is True
    assert result.bootstrap_run is not None


def test_start_reports_not_ready_when_bootstrap_fails():
    class FakeState:
        ready_for_command = False

    class FakeRun:
        state = FakeState()

    class FakeManager:
        def needs_bootstrap(self):
            return True

        def ensure_ready(self, **kwargs):
            return FakeRun()

    result = BootstrapStartup(FakeManager()).start()

    assert result.ready is False
    assert result.bootstrapped is True
