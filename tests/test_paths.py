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
