"""Regression tests for the shared platform path helpers."""

from pathlib import Path, PosixPath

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
    assert displayed["Database"] == str(data_dir / "auth_users.db")
    assert displayed["Logs"] == str(Path.home() / ".elara" / "logs")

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


def test_lifecycle_constants_use_legacy_runtime_locations():
    from elara.cli import lifecycle

    assert lifecycle.DEFAULT_PID_DIR == Path.home() / ".elara"
    assert lifecycle.PID_FILE == Path.home() / ".elara" / "server.pid"
    assert lifecycle.LOG_DIR == Path.home() / ".elara" / "logs"

def test_legacy_adapter_base_paths_preserve_platform_locations(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))

    assert paths.get_adapter_base_dir(is_windows=True) == tmp_path / "roaming" / ".elara"
    assert paths.get_adapter_base_dir(is_macos=True) == (
        Path.home() / "Library" / "Application Support" / ".elara"
    )
    assert paths.get_adapter_base_dir() == Path.home() / ".elara"
    assert paths.get_adapter_base_dir(is_termux=True) == Path(
        "/data/data/com.termux/files/home/.elara"
    )


def test_legacy_adapter_windows_fallback_when_appdata_missing(monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)

    assert paths.get_adapter_base_dir(is_windows=True) == (
        Path.home() / "AppData" / "Roaming" / ".elara"
    )


def test_legacy_adapter_whatsapp_paths_preserve_termux_layout():
    assert paths.get_adapter_whatsapp_data_dir(is_termux=True) == Path(
        "/data/data/com.termux/files/whatsapp"
    )
    assert paths.get_adapter_whatsapp_data_dir() == Path.home() / ".elara" / "whatsapp"

def test_legacy_adapter_whatsapp_roots_follow_platform(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))

    assert paths.get_adapter_whatsapp_data_dir(is_windows=True) == (
        tmp_path / "roaming" / ".elara" / "whatsapp"
    )
    assert paths.get_adapter_whatsapp_data_dir(is_macos=True) == (
        Path.home() / "Library" / "Application Support" / ".elara" / "whatsapp"
    )


def test_data_dir_honors_explicit_override(tmp_path, monkeypatch):
    override = tmp_path / "explicit-data"
    monkeypatch.setenv("ELARA_DATA_DIR", str(override))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))

    assert paths.get_data_dir() == override


def test_data_dir_uses_xdg_default_on_linux(tmp_path, monkeypatch):
    monkeypatch.delenv("ELARA_DATA_DIR", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setattr(paths.os, "name", "posix")
    monkeypatch.setattr(paths.sys, "platform", "linux")

    assert paths.get_data_dir() == tmp_path / "xdg-data" / "elara"


def test_data_dir_uses_linux_home_default_without_xdg(tmp_path, monkeypatch):
    monkeypatch.delenv("ELARA_DATA_DIR", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(paths.os, "name", "posix")
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.setattr(paths.Path, "home", lambda: tmp_path)

    assert paths.get_data_dir() == tmp_path / ".local" / "share" / "elara"


def test_data_dir_uses_windows_local_appdata(tmp_path, monkeypatch):
    monkeypatch.delenv("ELARA_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setattr(paths, "Path", PosixPath)
    monkeypatch.setattr(paths.os, "name", "nt")

    assert paths.get_data_dir() == tmp_path / "Local" / "ELARA"


def test_data_dir_uses_windows_fallback_when_local_appdata_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("ELARA_DATA_DIR", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setattr(paths, "Path", PosixPath)
    monkeypatch.setattr(paths.os, "name", "nt")

    assert paths.get_data_dir() == tmp_path / "Roaming" / "ELARA"


def test_data_dir_uses_macos_application_support(tmp_path, monkeypatch):
    monkeypatch.delenv("ELARA_DATA_DIR", raising=False)
    monkeypatch.setattr(paths, "Path", PosixPath)
    monkeypatch.setattr(paths.os, "name", "posix")
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    monkeypatch.setattr(paths.Path, "home", lambda: tmp_path)

    assert paths.get_data_dir() == tmp_path / "Library" / "Application Support" / "ELARA"


def test_path_inventory_is_read_only_and_reports_storage_locations(tmp_path, monkeypatch):
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    runtime_dir = tmp_path / "runtime"
    wa_session = tmp_path / "whatsapp" / "session.db"
    wa_media = tmp_path / "whatsapp" / "media"
    config_dir.mkdir()
    (config_dir / "settings.json").write_text("{}")
    data_dir.mkdir()
    (data_dir / "auth_users.db").write_bytes(b"db")

    monkeypatch.setattr(config_cmd, "get_config_dir", lambda: config_dir)
    monkeypatch.setattr(config_cmd, "get_data_dir", lambda: data_dir)
    monkeypatch.setattr(config_cmd, "get_runtime_dir", lambda: runtime_dir)
    monkeypatch.setattr(config_cmd, "get_runtime_log_dir", lambda: runtime_dir / "logs")
    monkeypatch.setattr(config_cmd, "get_whatsapp_session_db", lambda: wa_session)
    monkeypatch.setattr(config_cmd, "get_whatsapp_media_dir", lambda: wa_media)
    monkeypatch.setattr(config_cmd.Path, "home", lambda: tmp_path)
    captured = {}
    monkeypatch.setattr(config_cmd, "print_json", lambda value: captured.update(value))

    class Args:
        json = True

    assert config_cmd._run_path(Args()) == 0
    assert captured["read_only"] is True
    paths_by_name = {item["name"]: item for item in captured["paths"]}
    assert paths_by_name["Configuration file"]["exists"] is True
    assert paths_by_name["Auth database"]["size_bytes"] == 2
    assert paths_by_name["WhatsApp session database"]["exists"] is False
    assert paths_by_name["Fallback encrypted master key"]["path"] == str(
        config_dir / ".elara_master_key.enc"
    )
    assert not runtime_dir.exists()
    assert not wa_session.exists()
