from argparse import Namespace
from pathlib import Path
import shutil
import pytest
import subprocess

import requests

from elara.cli.commands import update_cmd


def test_default_update_fails_closed_without_claiming_success(capsys):
    result = update_cmd.run(Namespace(check=False, channel=None, version=None))

    output = capsys.readouterr().out
    assert result == 1
    assert "Automatic updates are not available yet" in output
    assert "No services were stopped" in output
    assert "Updated to" not in output


def test_channel_change_is_rejected_without_mutation(capsys):
    result = update_cmd.run(Namespace(check=False, channel="beta", version=None))

    assert result == 1
    assert "No settings were changed" in capsys.readouterr().out


def test_version_install_is_rejected_without_mutation(capsys):
    result = update_cmd.run(Namespace(check=False, channel=None, version="0.2.0"))

    assert result == 1
    assert "No files were changed" in capsys.readouterr().out


def test_legacy_shell_updater_is_disabled_without_touching_install(tmp_path):
    if shutil.which("bash") is None:
        pytest.skip("legacy updater is a Bash script; Bash is unavailable")
    repo_root = Path(__file__).resolve().parents[2]
    install_dir = tmp_path / "existing-install"
    install_dir.mkdir()
    marker = install_dir / "keep.txt"
    marker.write_text("preserve me", encoding="utf-8")

    result = subprocess.run(
        ["bash", str(repo_root / "scripts" / "update.sh")],
        capture_output=True,
        text=True,
        check=False,
        env={
            **__import__("os").environ,
            "HOME": str(tmp_path),
            "ELARA_INSTALL_DIR": str(install_dir),
        },
        timeout=10,
    )

    assert result.returncode == 1
    assert "legacy shell updater is disabled" in result.stderr
    assert marker.read_text(encoding="utf-8") == "preserve me"


def test_check_reports_latest_stable_release(monkeypatch, capsys):
    monkeypatch.setattr(update_cmd, "_current_version", lambda: "0.1.0")
    monkeypatch.setattr(update_cmd, "_latest_release", lambda channel: "0.2.0")

    result = update_cmd.run(Namespace(check=True, channel=None, version=None))

    assert result == 0
    assert "Update available: 0.1.0 -> 0.2.0" in capsys.readouterr().out


def test_check_handles_network_failure(monkeypatch, capsys):
    def fail(channel):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(update_cmd, "_current_version", lambda: "0.1.0")
    monkeypatch.setattr(update_cmd, "_latest_release", fail)

    result = update_cmd.run(Namespace(check=True, channel=None, version=None))

    assert result == 1
    assert "Could not check for updates" in capsys.readouterr().out


def test_latest_release_skips_prereleases_for_stable(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [
                {"tag_name": "v0.3.0-beta.1", "prerelease": True, "draft": False},
                {"tag_name": "v0.2.0", "prerelease": False, "draft": False},
            ]

    monkeypatch.setattr(update_cmd.requests, "get", lambda *args, **kwargs: Response())

    assert update_cmd._latest_release("stable") == "0.2.0"
