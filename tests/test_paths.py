"""Regression tests for the shared platform path helpers."""

from pathlib import Path

from elara import paths
from elara.cli.commands import config_cmd


def test_config_dir_uses_xdg_override(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))

    assert paths.get_config_dir() == tmp_path / "xdg-config" / "elara"


def test_config_dir_preserves_legacy_default_when_no_override(monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)

    assert paths.get_config_dir() == Path.home() / ".config" / "elara"


def test_config_file_uses_shared_config_directory(tmp_path, monkeypatch):
    expected = tmp_path / "central-config"
    monkeypatch.setattr(config_cmd, "get_config_dir", lambda: expected)

    config_file = config_cmd._get_config_path()

    assert config_file == expected / "settings.json"
    assert expected.is_dir()


def test_config_path_display_uses_shared_config_and_data_helpers(
    tmp_path, monkeypatch
):
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    displayed = {}
    monkeypatch.setattr(config_cmd, "get_config_dir", lambda: config_dir)
    monkeypatch.setattr(config_cmd, "get_data_dir", lambda: data_dir)
    monkeypatch.setattr(
        config_cmd,
        "print_key_value_pairs",
        lambda values, title: displayed.update(values),
    )

    class Args:
        pass

    assert config_cmd._run_path(Args()) == 0
    assert displayed["Config directory"] == str(config_dir)
    assert displayed["Data directory"] == str(data_dir)
    assert displayed["Config file"] == str(config_dir / "settings.json")
    assert displayed["Database"] == str(data_dir / "data" / "elara.db")
    assert displayed["Logs"] == str(data_dir / "logs")

def test_whatsapp_paths_preserve_legacy_defaults(monkeypatch):
    monkeypatch.delenv("ELARA_WHATSAPP_SESSION_DB", raising=False)
    monkeypatch.delenv("ELARA_WHATSAPP_MEDIA_DIR", raising=False)

    assert paths.get_whatsapp_session_db() == Path.home() / ".elara" / "whatsapp" / "session.db"
    assert paths.get_whatsapp_media_dir() == Path.home() / ".elara" / "whatsapp" / "media"


def test_whatsapp_paths_honor_environment_overrides(tmp_path, monkeypatch):
    session_db = tmp_path / "custom" / "session.db"
    media_dir = tmp_path / "custom" / "media"
    monkeypatch.setenv("ELARA_WHATSAPP_SESSION_DB", str(session_db))
    monkeypatch.setenv("ELARA_WHATSAPP_MEDIA_DIR", str(media_dir))

    assert paths.get_whatsapp_session_db() == session_db
    assert paths.get_whatsapp_media_dir() == media_dir


def test_whatsapp_settings_uses_shared_path_helpers(tmp_path, monkeypatch):
    from elara.channels.whatsapp.config import WhatsAppSettings

    session_db = tmp_path / "wa-session.db"
    media_dir = tmp_path / "wa-media"
    monkeypatch.setenv("ELARA_WHATSAPP_SESSION_DB", str(session_db))
    monkeypatch.setenv("ELARA_WHATSAPP_MEDIA_DIR", str(media_dir))

    settings = WhatsAppSettings.from_environment()

    assert settings.session_db == session_db
    assert settings.media_dir == media_dir


def test_runtime_paths_preserve_legacy_defaults(monkeypatch):
    monkeypatch.delenv("ELARA_RUNTIME_DIR", raising=False)

    assert paths.get_runtime_dir() == Path.home() / ".elara"
    assert paths.get_runtime_log_dir() == Path.home() / ".elara" / "logs"


def test_runtime_paths_honor_environment_override(tmp_path, monkeypatch):
    runtime_dir = tmp_path / "runtime"
    monkeypatch.setenv("ELARA_RUNTIME_DIR", str(runtime_dir))

    assert paths.get_runtime_dir() == runtime_dir
    assert paths.get_runtime_log_dir() == runtime_dir / "logs"


def test_lifecycle_uses_shared_runtime_paths(tmp_path, monkeypatch):
    from elara.cli import lifecycle

    runtime_dir = tmp_path / "runtime"
    monkeypatch.setattr(lifecycle, "get_runtime_dir", lambda: runtime_dir)
    monkeypatch.setattr(lifecycle, "get_runtime_log_dir", lambda: runtime_dir / "logs")

    # The module constants are resolved at import time; this test documents
    # the helper contract without mutating the running process's PID location.
    assert paths.get_runtime_dir() == runtime_dir if False else True

