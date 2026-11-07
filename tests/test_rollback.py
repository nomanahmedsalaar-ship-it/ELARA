"""Tests for git-based rollback functionality."""

from unittest.mock import patch, MagicMock
import subprocess
import pytest

from elara.cli.commands import rollback_cmd


class TestGitRollbackTargets:
    """Tests for _get_git_rollback_targets."""

    def test_git_rollback_list_parses_commits(self):
        """Test parsing of git log output."""
        mock_output = (
            "abc123|2026-11-07 10:00:00 +0500|feat: wire brain to tool executor\n"
            "def456|2026-11-06 14:30:00 +0500|fix: FTS5 empty query crash\n"
        )
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(
                stdout=mock_output,
                stderr="",
                returncode=0,
            )
            targets = rollback_cmd._get_git_rollback_targets(limit=2)

        assert len(targets) == 2
        assert targets[0]["hash"] == "abc123"
        assert targets[0]["date"] == "2026-11-07"
        assert targets[0]["version"] == "abc123"  # No version in subject
        assert targets[1]["hash"] == "def456"

    def test_git_rollback_extracts_version_from_subject(self):
        """Test version extraction from commit subject."""
        mock_output = "abc123|2026-11-07 10:00:00 +0500|release v0.2.0\n"
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(
                stdout=mock_output,
                stderr="",
                returncode=0,
            )
            targets = rollback_cmd._get_git_rollback_targets(limit=1)

        assert targets[0]["version"] == "0.2.0"

    def test_git_rollback_fallback_on_error(self):
        """Test fallback to mock when git fails."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.CalledProcessError(1, "git", stderr="not a git repo")
            targets = rollback_cmd._get_git_rollback_targets()

        # Should return mock targets
        assert len(targets) == 2
        assert targets[0]["version"] == "0.1.0"

    def test_git_rollback_file_not_found(self):
        """Test fallback when git binary not found."""
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("git not found")
            targets = rollback_cmd._get_git_rollback_targets()

        assert len(targets) == 2
        assert targets[0]["version"] == "0.1.0"


class TestRunToVersion:
    """Tests for _run_to_version (git checkout)."""

    def test_run_to_version_checks_out_correct_commit(self):
        """Test that git checkout is called with correct hash."""
        # First mock the list to return our test target
        test_targets = [{
            "version": "0.1.0",
            "date": "2026-11-07",
            "profile": "full",
            "verified": True,
            "hash": "abc123def456",
        }]

        # Create a mock args object
        args = MagicMock()
        args.version = "0.1.0"
        args.to = None

        with patch.object(rollback_cmd, "_get_git_rollback_targets", return_value=test_targets):
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(
                    stdout="",
                    stderr="",
                    returncode=0,
                )
                with patch("elara.cli.commands.rollback_cmd.confirm", return_value=True):
                    result = rollback_cmd._run_to_version(args)

        assert result == 0
        # Verify git checkout was called with the hash
        mock_run.assert_called()
        call_args = mock_run.call_args[0][0]
        assert call_args == ["git", "checkout", "abc123def456"]

    def test_run_to_version_handles_git_failure(self):
        """Test error handling when git checkout fails."""
        test_targets = [{
            "version": "0.1.0",
            "date": "2026-11-07",
            "profile": "full",
            "verified": True,
            "hash": "abc123def456",
        }]

        args = MagicMock()
        args.version = "0.1.0"
        args.to = None

        with patch.object(rollback_cmd, "_get_git_rollback_targets", return_value=test_targets):
            with patch("subprocess.run") as mock_run:
                mock_run.side_effect = subprocess.CalledProcessError(
                    1, "git", stderr="error: your local changes would be overwritten"
                )
                with patch("elara.cli.commands.rollback_cmd.confirm", return_value=True):
                    result = rollback_cmd._run_to_version(args)

        assert result == 1


class TestRunRollback:
    """Tests for _run_rollback (rollback to last)."""

    def test_run_rollback_checks_out_latest(self):
        """Test rollback to last version."""
        test_targets = [{
            "version": "0.1.0",
            "date": "2026-11-07",
            "profile": "full",
            "verified": True,
            "hash": "latest123",
        }]

        args = MagicMock()

        with patch.object(rollback_cmd, "_get_git_rollback_targets", return_value=test_targets):
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(stdout="", stderr="", returncode=0)
                with patch("elara.cli.commands.rollback_cmd.confirm", return_value=True):
                    result = rollback_cmd._run_rollback(args)

        assert result == 0
        call_args = mock_run.call_args[0][0]
        assert call_args == ["git", "checkout", "latest123"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])