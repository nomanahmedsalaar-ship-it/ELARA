"""Safety tests for the read-only rollback history command."""
from unittest.mock import MagicMock, patch
import subprocess

from elara.cli.commands import rollback_cmd


def test_git_history_is_never_marked_as_verified_restore():
    output = "abc123def456|2026-12-01 10:00:00 +0500|release v0.2.0\n"
    with patch("subprocess.run", return_value=MagicMock(stdout=output)):
        targets = rollback_cmd._get_git_rollback_targets(limit=1)
    assert len(targets) == 1
    assert targets[0]["version"] == "0.2.0"
    assert targets[0]["verified"] is False
    assert targets[0]["profile"] == "source history"


def test_git_history_failure_returns_no_fake_targets():
    with patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "git")):
        assert rollback_cmd._get_git_rollback_targets() == []


def test_git_missing_returns_no_fake_targets():
    with patch("subprocess.run", side_effect=FileNotFoundError):
        assert rollback_cmd._get_git_rollback_targets() == []


def test_specific_rollback_is_blocked_without_checkout():
    args = MagicMock()
    with patch("subprocess.run") as run:
        result = rollback_cmd._run_to_version(args)
    assert result == 1
    run.assert_not_called()


def test_general_rollback_is_blocked_without_checkout():
    args = MagicMock()
    with patch("subprocess.run") as run:
        result = rollback_cmd._run_rollback(args)
    assert result == 1
    run.assert_not_called()


def test_cli_to_subcommand_is_also_blocked():
    args = MagicMock()
    args.rollback_command = "to"
    with patch("subprocess.run") as run:
        result = rollback_cmd.run(args)
    assert result == 1
    run.assert_not_called()
