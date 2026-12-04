"""Immutable identity binding for Guardian-authorized tool actions.

The digest deliberately covers the caller, session, tool name, and complete
argument object. A later approval/consume operation must compare this digest
rather than relying on a display command or a partial target string.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


def action_binding_digest(
    *,
    user_id: str,
    session_id: str,
    tool_name: str,
    arguments: Mapping[str, Any],
) -> str:
    """Return a deterministic SHA-256 digest for one exact tool action.

    Raises ValueError for missing identity fields or values that cannot be
    represented as strict JSON. NaN and Infinity are rejected because their
    encodings are not interoperable JSON values.
    """
    for field_name, value in (
        ("user_id", user_id),
        ("session_id", session_id),
        ("tool_name", tool_name),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} must be a non-empty string")

    if not isinstance(arguments, Mapping):
        raise ValueError("arguments must be a mapping")
    if any(not isinstance(key, str) for key in arguments):
        raise ValueError("argument names must be strings")

    payload = {
        "user_id": user_id,
        "session_id": session_id,
        "tool_name": tool_name,
        "arguments": dict(arguments),
    }
    try:
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("action arguments must contain strict JSON values") from exc

    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class ActionBinding:
    """Immutable, non-secret identity of an action awaiting approval."""

    user_id: str
    session_id: str
    tool_name: str
    digest: str

    @classmethod
    def from_action(
        cls,
        *,
        user_id: str,
        session_id: str,
        tool_name: str,
        arguments: Mapping[str, Any],
    ) -> "ActionBinding":
        return cls(
            user_id=user_id,
            session_id=session_id,
            tool_name=tool_name,
            digest=action_binding_digest(
                user_id=user_id,
                session_id=session_id,
                tool_name=tool_name,
                arguments=arguments,
            ),
        )

    def matches(
        self,
        *,
        user_id: str,
        session_id: str,
        tool_name: str,
        arguments: Mapping[str, Any],
    ) -> bool:
        """Compare a candidate action to this binding without leaking details."""
        try:
            candidate = action_binding_digest(
                user_id=user_id,
                session_id=session_id,
                tool_name=tool_name,
                arguments=arguments,
            )
        except (TypeError, ValueError):
            return False
        return (
            self.user_id == user_id
            and self.session_id == session_id
            and self.tool_name == tool_name
            and hashlib.sha256(self.digest.encode("ascii")).digest()
            == hashlib.sha256(candidate.encode("ascii")).digest()
        )


__all__ = ["ActionBinding", "action_binding_digest"]
