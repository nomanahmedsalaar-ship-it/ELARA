from argparse import Namespace
from pathlib import PosixPath

from elara.cli.commands import uninstall_cmd


def test_keep_data_refuses_to_delete_overlapping_install_directory(
    tmp_path, monkeypatch, capsys
):
    install_root = tmp_path / "ELARA"
    install_root.mkdir()
    sentinel = install_root / "user-data.db"
    sentinel.write_text("keep me", encoding="utf-8")

    monkeypatch.setattr(uninstall_cmd.os, "name", "nt")
    monkeypatch.setattr(uninstall_cmd, "Path", PosixPath)
    monkeypatch.setattr(uninstall_cmd, "_installation_root", lambda: install_root)
    monkeypatch.setattr(uninstall_cmd, "get_data_dir", lambda: install_root)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))

    result = uninstall_cmd.run(
        Namespace(force=True, keep_data=True, keep_config=False)
    )

    assert result == 1
    assert sentinel.read_text(encoding="utf-8") == "keep me"
    assert "No files were removed" in capsys.readouterr().out


def test_keep_data_refuses_to_delete_nested_data_directory(
    tmp_path, monkeypatch, capsys
):
    install_root = tmp_path / "ELARA"
    data_root = install_root / "data"
    data_root.mkdir(parents=True)
    sentinel = data_root / "user-data.db"
    sentinel.write_text("keep me", encoding="utf-8")

    monkeypatch.setattr(uninstall_cmd.os, "name", "nt")
    monkeypatch.setattr(uninstall_cmd, "Path", PosixPath)
    monkeypatch.setattr(uninstall_cmd, "_installation_root", lambda: install_root)
    monkeypatch.setattr(uninstall_cmd, "get_data_dir", lambda: data_root)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))

    result = uninstall_cmd.run(
        Namespace(force=True, keep_data=True, keep_config=False)
    )

    assert result == 1
    assert sentinel.read_text(encoding="utf-8") == "keep me"
    output = " ".join(capsys.readouterr().out.split())
    assert "inside the installation directory" in output
