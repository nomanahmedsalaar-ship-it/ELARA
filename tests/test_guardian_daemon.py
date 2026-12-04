"""Tests for standalone Guardian daemon startup and token lifecycle."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from elara.security.guardian import GuardianConfig, SecurityGuardian


def test_guardian_token_is_persistent_and_private(tmp_path: Path) -> None:
    token_path = tmp_path / "run" / "guardian.token"
    socket_path = tmp_path / "run" / "guardian.sock"

    first = GuardianConfig(socket_path=socket_path, token_file=token_path)
    second = GuardianConfig(socket_path=socket_path, token_file=token_path)

    assert first.token == second.token
    assert len(first.token) == 64
    assert stat.S_IMODE(token_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(token_path.parent.stat().st_mode) == 0o700


def test_guardian_refuses_group_or_world_readable_token(tmp_path: Path) -> None:
    token_path = tmp_path / "guardian.token"
    token_path.write_text("ab" * 32, encoding="ascii")
    token_path.chmod(0o644)

    with pytest.raises(RuntimeError, match="permissions must be 0600"):
        GuardianConfig(socket_path=tmp_path / "guardian.sock", token_file=token_path)


def test_guardian_refuses_malformed_token_file(tmp_path: Path) -> None:
    token_path = tmp_path / "guardian.token"
    token_path.write_text("not-a-key", encoding="ascii")
    token_path.chmod(0o600)

    with pytest.raises(RuntimeError, match="64-character hex token"):
        GuardianConfig(socket_path=tmp_path / "guardian.sock", token_file=token_path)


@pytest.mark.asyncio
async def test_guardian_stop_removes_its_socket(tmp_path: Path) -> None:
    socket_path = tmp_path / "run" / "guardian.sock"
    guardian = SecurityGuardian(
        GuardianConfig(socket_path=socket_path, token="test-daemon-token")
    )

    await guardian.start()
    assert socket_path.is_socket()

    await guardian.stop()
    assert not socket_path.exists()


@pytest.mark.asyncio
async def test_second_guardian_cannot_unlink_active_daemon(tmp_path: Path) -> None:
    socket_path = tmp_path / "run" / "guardian.sock"
    first = SecurityGuardian(
        GuardianConfig(socket_path=socket_path, token="first-daemon-token")
    )
    second = SecurityGuardian(
        GuardianConfig(socket_path=socket_path, token="second-daemon-token")
    )

    await first.start()
    try:
        with pytest.raises(RuntimeError, match="already listening"):
            await second.start()
        assert socket_path.is_socket()
    finally:
        await second.stop()
        assert socket_path.is_socket()
        await first.stop()

    assert not socket_path.exists()


def test_guardian_command_is_available_from_cli(tmp_path: Path) -> None:
    from elara.cli.main import create_parser

    parsed = create_parser().parse_args(["guardian", "--socket", str(tmp_path / "guardian.sock")])
    assert parsed.command == "guardian"
    assert parsed.socket == str(tmp_path / "guardian.sock")
