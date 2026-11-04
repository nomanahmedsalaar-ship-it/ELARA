from elara.config import ElaraSettings
from elara.core import ElaraCore
from elara.identity import ElaraIdentity
from elara.state import StateManager


class ReadyBootstrap:
    def start(self, **kwargs):
        return type("StartupResult", (), {"ready": True})()


def test_identity_defaults() -> None:
    identity = ElaraIdentity()

    assert identity.name == "ELARA"
    assert identity.gender == "female"
    assert identity.creator == "Noman"
    assert identity.role == "Personal AI Operating Layer"
    assert identity.wake_word == "Hey ELARA"


def test_state_manager_lifecycle() -> None:
    manager = StateManager()

    assert manager.state.online is False
    assert manager.state.mode == "offline"

    manager.set_online()

    assert manager.state.online is True
    assert manager.state.mode == "online"
    assert manager.state.started_at is not None

    manager.set_offline()

    assert manager.state.online is False
    assert manager.state.mode == "offline"


def test_settings_defaults() -> None:
    settings = ElaraSettings.from_environment()

    assert settings.app_name == "ELARA"
    assert settings.environment == "development"
    assert settings.log_level == "INFO"
    assert settings.ollama_timeout == 180


def test_core_lifecycle() -> None:
    core = ElaraCore(bootstrap_startup=ReadyBootstrap())

    assert core.online is False

    core.start()

    assert core.online is True
    assert core.state_manager.state.mode == "online"

    core.stop()

    assert core.online is False
    assert core.state_manager.state.mode == "offline"
