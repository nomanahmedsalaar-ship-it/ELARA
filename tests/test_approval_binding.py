from __future__ import annotations

import pytest

from elara.security.approval_binding import ActionBinding, action_binding_digest


def test_digest_is_stable_across_mapping_key_order() -> None:
    first = action_binding_digest(
        user_id="user-1",
        session_id="session-1",
        tool_name="file_edit",
        arguments={"path": "/tmp/a", "content": "hello"},
    )
    second = action_binding_digest(
        user_id="user-1",
        session_id="session-1",
        tool_name="file_edit",
        arguments={"content": "hello", "path": "/tmp/a"},
    )
    assert first == second


@pytest.mark.parametrize(
    ("change",),
    [
        ({"user_id": "user-2"},),
        ({"session_id": "session-2"},),
        ({"tool_name": "file_delete"},),
        ({"arguments": {"path": "/tmp/b", "content": "hello"}},),
        ({"arguments": {"path": "/tmp/a", "content": "changed"}},),
    ],
)
def test_binding_rejects_any_action_identity_change(change: dict) -> None:
    original = {
        "user_id": "user-1",
        "session_id": "session-1",
        "tool_name": "file_edit",
        "arguments": {"path": "/tmp/a", "content": "hello"},
    }
    binding = ActionBinding.from_action(**original)
    candidate = {**original, **change}
    assert not binding.matches(**candidate)


def test_binding_accepts_exact_action() -> None:
    binding = ActionBinding.from_action(
        user_id="user-1",
        session_id="session-1",
        tool_name="terminal",
        arguments={"command": "echo safe"},
    )
    assert binding.matches(
        user_id="user-1",
        session_id="session-1",
        tool_name="terminal",
        arguments={"command": "echo safe"},
    )


@pytest.mark.parametrize(
    "identity",
    [
        {"user_id": "", "session_id": "s", "tool_name": "terminal"},
        {"user_id": "u", "session_id": "", "tool_name": "terminal"},
        {"user_id": "u", "session_id": "s", "tool_name": ""},
    ],
)
def test_digest_rejects_missing_identity(identity: dict) -> None:
    with pytest.raises(ValueError):
        action_binding_digest(**identity, arguments={})


def test_digest_rejects_non_json_arguments() -> None:
    with pytest.raises(ValueError, match="strict JSON"):
        action_binding_digest(
            user_id="u",
            session_id="s",
            tool_name="terminal",
            arguments={"not_json": object()},
        )


def test_digest_rejects_nan() -> None:
    with pytest.raises(ValueError, match="strict JSON"):
        action_binding_digest(
            user_id="u",
            session_id="s",
            tool_name="terminal",
            arguments={"value": float("nan")},
        )
