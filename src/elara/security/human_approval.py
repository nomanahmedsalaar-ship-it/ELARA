"""Cryptographic human-approval primitives for Guardian.

This in-memory protocol core is not wired into ToolDecisionRunner until
Guardian IPC, durable enrollment, and end-to-end integration are complete.
Restarting the authority discards every challenge, which is fail-closed.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable, Mapping

from elara.security.approver_registry import ApproverRegistry

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

_DOMAIN = b"ELARA-HUMAN-APPROVAL-v1\x00"
_MAX_TTL_SECONDS = 300


class ApprovalProtocolError(ValueError):
    """Raised when an approval request or decision is invalid."""


def _validate_json_value(value: object) -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not __import__("math").isfinite(value):
            raise ApprovalProtocolError("non-finite numbers are not valid action arguments")
        return
    if isinstance(value, list):
        for item in value:
            _validate_json_value(item)
        return
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ApprovalProtocolError("action argument object keys must be strings")
        for item in value.values():
            _validate_json_value(item)
        return
    raise ApprovalProtocolError("action arguments must contain strict JSON values")


@dataclass(frozen=True)
class ActionIdentity:
    user_id: str
    session_id: str
    tool_name: str
    arguments: Mapping[str, object]
    tool_version: str = ""

    def canonical_payload(self) -> bytes:
        if not all(isinstance(value, str) and value.strip() for value in (
            self.user_id, self.session_id, self.tool_name
        )):
            raise ApprovalProtocolError("user, session, and tool identifiers are required")
        if not isinstance(self.arguments, Mapping):
            raise ApprovalProtocolError("tool arguments must be an object")
        if not isinstance(self.tool_version, str):
            raise ApprovalProtocolError("tool version must be a string")
        _validate_json_value(dict(self.arguments))
        try:
            return json.dumps(
                {
                    "user_id": self.user_id,
                    "session_id": self.session_id,
                    "tool_name": self.tool_name,
                    "tool_version": self.tool_version,
                    "arguments": dict(self.arguments),
                },
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError, UnicodeError) as exc:
            raise ApprovalProtocolError("action contains non-canonical JSON values") from exc

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.canonical_payload()).hexdigest()


@dataclass(frozen=True)
class ApprovalChallenge:
    challenge_id: str
    nonce: str
    action_digest: str
    user_id: str
    session_id: str
    tool_name: str
    expires_at: float


@dataclass(frozen=True)
class ConsumedApproval:
    approver_id: str
    action_digest: str
    arguments: dict[str, object]


@dataclass
class _Pending:
    challenge: ApprovalChallenge
    action_json: bytes
    decision: str | None = None
    approver_id: str | None = None
    consumed: bool = False


class HumanApprovalAuthority:
    """Verify per-approver Ed25519 decisions and consume them exactly once.

    The audit callback is mandatory and receives metadata only, never arguments
    or private credentials. An audit exception aborts the state transition.
    """

    def __init__(
        self,
        audit: Callable[[dict[str, str]], None],
        clock: Callable[[], float] = time.time,
        registry: ApproverRegistry | None = None,
    ) -> None:
        if not callable(audit):
            raise ApprovalProtocolError("a durable audit callback is required")
        self._audit = audit
        self._clock = clock
        self._registry = registry
        self._approvers: dict[str, tuple[Ed25519PublicKey, frozenset[str]]] = {}
        if self._registry is not None:
            try:
                self._approvers = {
                    approver_id: (Ed25519PublicKey.from_public_bytes(public_key), allowed_users)
                    for approver_id, (public_key, allowed_users) in self._registry.list_approvers().items()
                }
            except Exception as exc:
                raise ApprovalProtocolError("durable approver registry could not be loaded") from exc
        self._pending: dict[str, _Pending] = {}
        self._lock = threading.RLock()

    def enroll_approver(
        self, approver_id: str, public_key_bytes: bytes, allowed_users: set[str]
    ) -> None:
        if (
            not isinstance(approver_id, str)
            or not approver_id.strip()
            or not isinstance(allowed_users, set)
            or not allowed_users
            or any(not isinstance(user_id, str) or not user_id.strip() for user_id in allowed_users)
        ):
            raise ApprovalProtocolError("approver identity and non-empty user scope are required")
        try:
            key = Ed25519PublicKey.from_public_bytes(public_key_bytes)
        except (TypeError, ValueError) as exc:
            raise ApprovalProtocolError("invalid Ed25519 public key") from exc
        with self._lock:
            if approver_id in self._approvers:
                raise ApprovalProtocolError("approver identity is already enrolled")
            if self._registry is not None:
                try:
                    self._registry.enroll(approver_id, public_key_bytes, allowed_users)
                except Exception as exc:
                    raise ApprovalProtocolError("durable approver enrollment failed") from exc
            else:
                self._audit({
                    "event": "human_approver_enrolled",
                    "approver_id": approver_id,
                    "user_scope_count": str(len(allowed_users)),
                })
            self._approvers[approver_id] = (key, frozenset(allowed_users))

    def revoke_approver(self, approver_id: str) -> None:
        with self._lock:
            if approver_id not in self._approvers:
                return
            if self._registry is not None:
                try:
                    self._registry.revoke(approver_id)
                except Exception as exc:
                    raise ApprovalProtocolError("durable approver revocation failed") from exc
            else:
                self._audit({
                    "event": "human_approver_revoked",
                    "approver_id": approver_id,
                })
            self._approvers.pop(approver_id, None)

    def create_challenge(
        self, action: ActionIdentity, ttl_seconds: int = _MAX_TTL_SECONDS
    ) -> ApprovalChallenge:
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= _MAX_TTL_SECONDS:
            raise ApprovalProtocolError("challenge expiry must be between 1 and 300 seconds")
        payload = action.canonical_payload()
        challenge = ApprovalChallenge(
            challenge_id=secrets.token_urlsafe(24),
            nonce=secrets.token_urlsafe(32),
            action_digest=hashlib.sha256(payload).hexdigest(),
            user_id=action.user_id,
            session_id=action.session_id,
            tool_name=action.tool_name,
            expires_at=self._clock() + ttl_seconds,
        )
        with self._lock:
            self._audit({
                "event": "human_approval_challenge_created",
                "challenge_id": challenge.challenge_id,
                "user_id": challenge.user_id,
                "session_id": challenge.session_id,
                "tool_name": challenge.tool_name,
                "action_digest": challenge.action_digest,
                "expires_at": str(challenge.expires_at),
            })
            self._pending[challenge.challenge_id] = _Pending(challenge, payload)
        return challenge

    @staticmethod
    def signing_payload(challenge: ApprovalChallenge, decision: str, approver_id: str) -> bytes:
        if decision not in {"approve", "deny"} or not approver_id:
            raise ApprovalProtocolError("decision must be approve or deny")
        body = {
            "approver_id": approver_id,
            "challenge_id": challenge.challenge_id,
            "decision": decision,
            "action_digest": challenge.action_digest,
            "nonce": challenge.nonce,
            "expires_at": challenge.expires_at,
        }
        return _DOMAIN + json.dumps(
            body, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")

    def submit_decision(
        self, challenge_id: str, approver_id: str, decision: str, signature: bytes
    ) -> None:
        with self._lock:
            pending = self._pending.get(challenge_id)
            if pending is None or pending.consumed or pending.decision is not None:
                raise ApprovalProtocolError("challenge is missing, decided, or consumed")
            challenge = pending.challenge
            if self._clock() >= challenge.expires_at:
                raise ApprovalProtocolError("challenge expired")
            enrolled = self._approvers.get(approver_id)
            if enrolled is None or challenge.user_id not in enrolled[1]:
                raise ApprovalProtocolError("approver is not authorized for this user")
            payload = self.signing_payload(challenge, decision, approver_id)
            try:
                enrolled[0].verify(signature, payload)
            except (InvalidSignature, TypeError) as exc:
                raise ApprovalProtocolError("invalid approver signature") from exc
            self._audit({
                "event": "human_approval_decision",
                "challenge_id": challenge_id,
                "approver_id": approver_id,
                "user_id": challenge.user_id,
                "action_digest": challenge.action_digest,
                "decision": decision,
            })
            pending.decision = decision
            pending.approver_id = approver_id

    def consume(self, challenge_id: str, action: ActionIdentity) -> ConsumedApproval:
        supplied = action.canonical_payload()
        supplied_digest = hashlib.sha256(supplied).hexdigest()
        with self._lock:
            pending = self._pending.get(challenge_id)
            if pending is None or pending.consumed or pending.decision != "approve":
                raise ApprovalProtocolError("approval is absent, denied, or already consumed")
            challenge = pending.challenge
            if self._clock() >= challenge.expires_at:
                raise ApprovalProtocolError("approval expired")
            enrolled = self._approvers.get(pending.approver_id or "")
            if enrolled is None or challenge.user_id not in enrolled[1]:
                raise ApprovalProtocolError("approver was revoked or is no longer authorized")
            if (
                supplied_digest != challenge.action_digest
                or supplied != pending.action_json
                or action.user_id != challenge.user_id
                or action.session_id != challenge.session_id
                or action.tool_name != challenge.tool_name
            ):
                raise ApprovalProtocolError("approved action identity does not match")
            self._audit({
                "event": "human_approval_consumed",
                "challenge_id": challenge_id,
                "approver_id": pending.approver_id or "",
                "user_id": challenge.user_id,
                "action_digest": challenge.action_digest,
                "decision": "approve",
            })
            pending.consumed = True
            arguments = json.loads(pending.action_json.decode("utf-8"))["arguments"]
            return ConsumedApproval(
                approver_id=pending.approver_id or "",
                action_digest=challenge.action_digest,
                arguments=arguments,
            )
