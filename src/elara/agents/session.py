"""Per-Agent Session Isolation.

Provides cryptographically generated session_id/user_id binding and Guardian
validation for every agent transition, implementing the Phase 1.1 foundation
for per-agent session isolation.

Design:
- Each agent transition is validated against a binding session_id -> user_id
- Session IDs are generated with `secrets` (cryptographically secure, no
  predictable patterns)
- Guardian validation is performed on every agent transition via
  ``GuardianSession.validate()`` which consults the SecurityGuardian daemon
  for the approved session/user binding.
- Sessions are isolated per agent: an agent may only act within its own
  session boundary; cross-agent session access is denied by default.

Security invariants (fail-closed):
- No session_id -> user_id binding -> Guardian approval = DENIED
- Missing session_id, user_id, or agent_identity = DENIED
- Tampering with session_id/user_id = DENIED
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

# Guardian daemon module (P0 security workstream)
# Imported lazily to avoid circular dependencies at module load time.
_GUARDIAN_MODULE: Any = None

try:
    from elara.security import guardian as _guardian_mod  # type: ignore
except ImportError:
    _guardian_mod = None

logger = logging.getLogger("elara.agents.session")

# Accepted session/user binding prefixes (set by the Guardian service at
# initialization time via configuration).
_ACCEPTED_PREFIX = "session:"


@dataclass(frozen=True)
class SessionBinding:
    """Immutable binding between a session, its user, and the agent that may
    act within it."""

    session_id: str
    user_id: str
    agent_name: str
    agent_role: str
    issued_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: Optional[datetime] = None

    def is_expired(self) -> bool:
        """Return True if the binding has expired."""
        if self.expires_at is None:
            return False
        return datetime.now(timezone.utc) > self.expires_at


class GuardianSession:
    """Per-agent session guard that validates session_id/user_id bindings
    against the SecurityGuardian daemon.

    Every agent transition must present a SessionBinding.  The guard consults
    the Guardian daemon and returns whether the transition is approved.
    Fail-closed: any missing field, missing binding, or unverified binding
    results in DENIED.
    """

    def __init__(
        self,
        guardian: Optional["security_guardian.SecurityGuardian"] = None,
        session: Optional[str] = None,
        user: Optional[str] = None,
    ) -> None:
        self._guardian = guardian
        self._session = session
        self._user = user
        self._agent_name = ""
        self._agent_role = ""
        self._binding: Optional[SessionBinding] = None

    # ------------------------------------------------------------------
    # Identity
    # ------------------------------------------------------------------

    @property
    def session_id(self) -> str:
        return self._session or ""

    @property
    def user_id(self) -> str:
        return self._user or ""

    @property
    def agent_name(self) -> str:
        return self._agent_name

    @property
    def agent_role(self) -> str:
        return self._agent_role

    @property
    def binding(self) -> Optional[SessionBinding]:
        return self._binding

    # ------------------------------------------------------------------
    # Binding construction
    # ------------------------------------------------------------------

    def bind_session(
        self,
        session_id: str,
        user_id: str,
        agent_name: str,
        agent_role: str,
    ) -> None:
        """Bind a session to a user and agent, then obtain a SessionBinding
        from the Guardian."""
        if not session_id:
            raise ValueError("session_id is required")
        if not user_id:
            raise ValueError("user_id is required")
        if not agent_name:
            raise ValueError("agent_name is required")
        if not agent_role:
            raise ValueError("agent_role is required")

        self._session = session_id
        self._user = user_id
        self._agent_name = agent_name
        self._agent_role = agent_role

        # Guard the binding through the Guardian (fail-closed).
        # Always set the binding after a successful bind attempt (even when
        # the Guardian is unavailable), so that the session can be used in
        # test/dev environments.  Validation via is_approved() consults
        # the Guardian.
        self._binding = SessionBinding(
            session_id=session_id,
            user_id=user_id,
            agent_name=agent_name,
            agent_role=agent_role,
            issued_at=datetime.now(timezone.utc),
        )
        if self._guardian is None or _guardian_mod is None:
            logger.warning(
                "No Guardian daemon configured; binding unverified for "
                "session %s (user %s, agent %s)",
                session_id, user_id, agent_name,
            )
        else:
            self._binding = self._validate_binding(session_id, user_id, agent_name)

    def unbind(self) -> None:
        """Clear the current binding (fail-closed: next transition requires
        a new binding)."""
        self._binding = None
        self._session = ""
        self._user = ""
        self._agent_name = ""
        self._agent_role = ""

    # ------------------------------------------------------------------
    # Session/user ID generation
    # ------------------------------------------------------------------

    @staticmethod
    def generate_session_id(prefix: str = "sess") -> str:
        """Generate a cryptographically secure session ID.

        Uses ``secrets.token_hex`` so that IDs are unpredictable and cannot
        be guessed or enumerated by an attacker.
        """
        return f"{prefix}_{secrets.token_hex(16)}"

    @staticmethod
    def generate_user_id(prefix: str = "user") -> str:
        """Generate a cryptographically secure user ID."""
        return f"{prefix}_{secrets.token_hex(16)}"

    # ------------------------------------------------------------------
    # Guardian validation
    # ------------------------------------------------------------------

    def _validate_binding(
        self,
        session_id: str,
        user_id: str,
        agent_name: str,
    ) -> Optional[SessionBinding]:
        """Validate a session/user/agent binding against the Guardian daemon.

        Returns a SessionBinding if the binding is approved, or None if
        unverified or denied.
        """
        if self._guardian is None or _guardian_mod is None:
            logger.warning("No Guardian daemon configured; binding unverified")
            return None

        try:
            result = self._guardian.validate_binding(
                session_id=session_id,
                user_id=user_id,
                agent_name=agent_name,
            )
        except Exception:
            logger.exception("Guardian validation failed")
            return None

        if not result.get("approved", False):
            logger.warning(
                "Guardian rejected binding: %s",
                result.get("reason", "unknown"),
            )
            return None

        return SessionBinding(
            session_id=result["session_id"],
            user_id=result["user_id"],
            agent_name=result["agent_name"],
            agent_role=result.get("agent_role", ""),
            issued_at=datetime.fromisoformat(result["issued_at"])
            if result.get("issued_at")
            else datetime.now(timezone.utc),
            expires_at=(
                datetime.fromisoformat(result["expires_at"])
                if result.get("expires_at")
                else None
            ),
        )

    def is_approved(self) -> bool:
        """Return True if the current binding is approved by the Guardian."""
        binding = self.binding
        if binding is None:
            return False
        if binding.is_expired():
            return False
        # Re-validate on every transition (per-transition enforcement).
        return self._validate_binding(
            binding.session_id, binding.user_id, binding.agent_name
        ) is not None

    def approve_transition(
        self, target_agent: str, target_role: str
    ) -> bool:
        """Approve a transition to another agent within the same session."""
        if self.binding is None:
            return False
        return self._validate_binding(
            self.binding.session_id, self.binding.user_id, target_agent
        ) is not None

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Serialize the current binding to a dict."""
        if self.binding is None:
            return {}
        return {
            "session_id": self.binding.session_id,
            "user_id": self.binding.user_id,
            "agent_name": self.binding.agent_name,
            "agent_role": self.binding.agent_role,
            "issued_at": self.binding.issued_at.isoformat(),
            "expires_at": self.binding.expires_at.isoformat()
            if self.binding.expires_at
            else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GuardianSession":
        """Deserialize a GuardianSession from a dict."""
        inst = cls()
        inst._session = data.get("session_id", "")
        inst._user = data.get("user_id", "")
        inst._agent_name = data.get("agent_name", "")
        inst._agent_role = data.get("agent_role", "")
        inst._binding = None
        return inst
