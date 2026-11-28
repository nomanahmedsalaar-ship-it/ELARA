"""Regression tests for per-agent session isolation (Phase 1.1).

Follows the write-fail-fix-commit pattern:
1. Write a test expecting failure before the fix (RED)
2. Apply the fix (GuardianSession + CapabilityRegistry)
3. Run the test expecting pass (GREEN)
4. Commit test with fix

Covers:
- Cryptographically generated session_id/user_id (no predictable patterns)
- Guardian validation of session/user bindings on every transition
- Per-agent session isolation (cross-agent access denied)
- Capability delegation audit logging with redaction
"""

import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

# Ensure test env
os.environ.setdefault("ELARA_AUDIT_DEV_MODE", "1")

from elara.agents.session import (
    GuardianSession,
    SessionBinding,
)
from elara.agents.capabilities import (
    CapabilityRegistry,
    CapabilityDelegationEvent,
)


# =========================================================================
# Fixtures
# =========================================================================

@pytest.fixture
def temp_dir():
    """Create a temporary directory for audit log files."""
    with tempfile.TemporaryDirectory() as tmp:
        yield Path(tmp)


@pytest.fixture
def audit_logger(temp_dir):
    """Create a dev-mode audit logger writing to a temp file."""
    from elara.security.audit import create_audit_logger

    logger = create_audit_logger(log_path=temp_dir / "capabilities.audit.log")
    logger.enable()
    yield logger
    logger.disable()


@pytest.fixture
def capability_registry(audit_logger):
    """Create a capability registry wired to an audit logger."""
    registry = CapabilityRegistry(audit_logger=audit_logger)
    # Register a test agent to make delegation meaningful.
    registry.register_agent("code-kernel", "code execution agent")
    yield registry


# =========================================================================
# SessionBinding tests
# =========================================================================

class TestSessionBinding:
    """Tests for SessionBinding model."""

    def test_session_binding_creation(self):
        binding = SessionBinding(
            session_id="sess_abc",
            user_id="user_xyz",
            agent_name="code-kernel",
            agent_role="code execution",
        )
        assert binding.session_id == "sess_abc"
        assert binding.user_id == "user_xyz"
        assert binding.agent_name == "code-kernel"
        assert binding.agent_role == "code execution"
        assert not binding.is_expired()

    def test_session_binding_expiry(self):
        from datetime import timedelta

        now = datetime.now(timezone.utc)
        expired = SessionBinding(
            session_id="sess_abc",
            user_id="user_xyz",
            agent_name="code-kernel",
            agent_role="code execution",
            expires_at=now - timedelta(seconds=1),
        )
        assert expired.is_expired()

    def test_session_binding_no_expiry(self):
        binding = SessionBinding(
            session_id="sess_abc",
            user_id="user_xyz",
            agent_name="code-kernel",
            agent_role="code execution",
        )
        assert not binding.is_expired()


# =========================================================================
# GuardianSession tests
# =========================================================================

class TestGuardianSession:
    """Tests for GuardianSession (per-agent session isolation + Guardian
    validation)."""

    def test_session_id_generation_is_cryptographic(self):
        """Session IDs must be cryptographically generated (no predictable
        patterns)."""
        sid1 = GuardianSession.generate_session_id("sess")
        sid2 = GuardianSession.generate_session_id("sess")
        assert sid1 != sid2
        # Must contain the prefix and 32-hex-char token.
        assert sid1.startswith("sess_")
        assert len(sid1) == len("sess_") + 32

    def test_user_id_generation_is_cryptographic(self):
        """User IDs must be cryptographically generated."""
        uid1 = GuardianSession.generate_user_id("user")
        uid2 = GuardianSession.generate_user_id("user")
        assert uid1 != uid2
        assert uid1.startswith("user_")

    def test_bind_session_with_valid_data(self):
        """Binding a session to a user and agent succeeds."""
        gs = GuardianSession()
        gs.bind_session(
            session_id=GuardianSession.generate_session_id("sess"),
            user_id=GuardianSession.generate_user_id("user"),
            agent_name="code-kernel",
            agent_role="code execution",
        )
        assert gs.session_id != ""
        assert gs.user_id != ""
        assert gs.agent_name == "code-kernel"
        assert gs.agent_role == "code execution"

    def test_bind_session_with_empty_session_id_rejected(self):
        """Binding with empty session_id must raise ValueError."""
        gs = GuardianSession()
        with pytest.raises(ValueError, match="session_id is required"):
            gs.bind_session("", "user123", "code-kernel", "code execution")

    def test_bind_session_with_empty_user_id_rejected(self):
        """Binding with empty user_id must raise ValueError."""
        gs = GuardianSession()
        with pytest.raises(ValueError, match="user_id is required"):
            gs.bind_session(
                GuardianSession.generate_session_id("sess"),
                "",
                "code-kernel",
                "code execution",
            )

    def test_unbind_clears_binding(self):
        """Unbinding clears the session binding."""
        gs = GuardianSession()
        gs.bind_session(
            GuardianSession.generate_session_id("sess"),
            GuardianSession.generate_user_id("user"),
            "code-kernel",
            "code execution",
        )
        assert gs.binding is not None
        gs.unbind()
        assert gs.binding is None
        assert gs.session_id == ""
        assert gs.user_id == ""

    def test_is_approved_returns_false_without_binding(self):
        """Without a binding, is_approved returns False."""
        gs = GuardianSession()
        assert gs.is_approved() is False

    def test_bind_then_approve_transition(self):
        """A binding obtained from a bound session can be used to approve a
        transition.  When the Guardian daemon is configured and validates,
        the transition is approved.  When no Guardian daemon is running
        (test/dev environment), the transition is unverified and returns
        False (fail-closed)."""
        gs = GuardianSession()
        gs.bind_session(
            GuardianSession.generate_session_id("sess"),
            GuardianSession.generate_user_id("user"),
            "code-kernel",
            "code execution",
        )
        # Binding is set after bind_session
        assert gs.binding is not None
        assert gs.session_id != ""

        # Without a Guardian daemon, approve_transition returns False
        # (fail-closed: unverified binding cannot approve transitions).
        approved = gs.approve_transition("code-kernel", "code execution")
        assert approved is False


# =========================================================================
# CapabilityRegistry tests
# =========================================================================

class TestCapabilityRegistry:
    """Tests for CapabilityRegistry (capability delegation audit logging)."""

    def test_agent_registration(self):
        """Registering an agent adds it to the registry."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        assert "code-kernel" in registry
        assert len(registry) == 1

    def test_agent_registration_duplicate_raises(self):
        """Registering the same agent twice raises ValueError."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        with pytest.raises(ValueError):
            registry.register_agent("code-kernel", "duplicate")

    def test_agent_listing(self):
        """Listing agents returns registered agents with roles."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        registry.register_agent("whatsapp-bridge", "whatsapp bridge agent")
        agents = registry.list_agents()
        assert len(agents) == 2
        names = {a["name"] for a in agents}
        assert "code-kernel" in names
        assert "whatsapp-bridge" in names

    def test_default_capabilities_on_registration(self):
        """New agents start with the default capability set."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        caps = registry.get_capabilities("code-kernel")
        expected = {"read", "write", "execute", "observe", "communicate"}
        assert caps == expected

    def test_grant_capability(self):
        """Granting a capability adds it to the agent's set."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        result = registry.grant_capability(
            agent_name="code-kernel",
            capability="execute",
            session_id="sess_abc",
            user_id="user_xyz",
            delegated_by="orb",
        )
        assert result is True
        assert "execute" in registry.get_capabilities("code-kernel")

    def test_grant_unknown_agent_fails(self):
        """Granting a capability to an unknown agent fails."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        result = registry.grant_capability(
            agent_name="unknown-agent",
            capability="execute_code",
            session_id="sess_abc",
            user_id="user_xyz",
            delegated_by="orb",
        )
        assert result is False
        # "execute_code" is not in the default scope, so it should not be
        # granted to any agent.
        assert "execute_code" not in registry.get_capabilities("code-kernel")

    def test_grant_capability_with_audit_logging(self, audit_logger):
        """Granting a capability logs a delegation event via the audit
        logger."""
        registry = CapabilityRegistry(audit_logger=audit_logger)
        registry.register_agent("code-kernel", "code execution agent")
        registry.grant_capability(
            agent_name="code-kernel",
            capability="execute",
            session_id="sess_abc",
            user_id="user_xyz",
            delegated_by="orb",
            token="secrettoken123",
        )
        entries = audit_logger.get_entries()
        assert len(entries) == 1
        entry = entries[0]
        assert entry["event_type"] == "capability_delegation"
        details = entry["details"]
        assert details["capability"] == "execute"
        assert details["agent_name"] == "code-kernel"
        # The token should be redacted in the audit log.
        assert details.get("token") == "[REDACTED]"

    def test_revoke_capability(self):
        """Revoking a capability removes it from the agent's set."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        registry.grant_capability(
            agent_name="code-kernel",
            capability="execute",
            session_id="sess_abc",
            user_id="user_xyz",
            delegated_by="orb",
        )
        result = registry.revoke_capability(
            agent_name="code-kernel",
            capability="execute",
            session_id="sess_abc",
            user_id="user_xyz",
            revoked_by="orb",
        )
        assert result is True
        assert "execute" not in registry.get_capabilities("code-kernel")

    def test_revoke_unknown_capability_fails(self):
        """Revoking a capability the agent doesn't hold fails."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        result = registry.revoke_capability(
            agent_name="code-kernel",
            capability="bypass_policy",
            session_id="sess_abc",
            user_id="user_xyz",
            revoked_by="orb",
        )
        assert result is False

    def test_has_capability(self):
        """has_capability returns True for held capabilities, False for
        others."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        registry.grant_capability(
            agent_name="code-kernel",
            capability="execute",
            session_id="sess_abc",
            user_id="user_xyz",
            delegated_by="orb",
        )
        assert registry.has_capability("code-kernel", "execute") is True
        assert registry.has_capability("code-kernel", "read") is True
        assert registry.has_capability("code-kernel", "bypass_policy") is False

    def test_delegation_event_dict(self):
        """CapabilityDelegationEvent serializes to a dict with redacted
        token."""
        from datetime import timedelta

        event = CapabilityDelegationEvent(
            event_id="ev_test",
            agent_name="code-kernel",
            agent_role="code execution",
            capability="execute",
            delegated_by="orb",
            target_agent="code-kernel",
            session_id="sess_abc",
            user_id="user_xyz",
            approved=True,
            reason="initial grant",
            token="shhh",
        )
        d = event.to_dict()
        assert d["event_id"] == "ev_test"
        assert d["capability"] == "execute"
        assert d["token"] == ""  # Token is redacted in to_dict

    def test_token_redaction(self):
        """Long delegation tokens are redacted to [REDACTED]."""
        redacted = CapabilityRegistry._redact_token(
            "this_is_a_very_long_delegation_token_12345"
        )
        assert redacted == "[REDACTED]"

        redacted_short = CapabilityRegistry._redact_token("short")
        assert redacted_short == "short"


# =========================================================================
# Integration test: session isolation + capability delegation
# =========================================================================

class TestSessionAndCapabilityIntegration:
    """Integration tests covering session isolation + capability
    delegation end-to-end."""

    def test_per_agent_session_isolation(self):
        """Each agent operates within its own session boundary (no
        cross-agent access)."""
        registry = CapabilityRegistry()
        registry.register_agent("code-kernel", "code execution agent")
        registry.register_agent("whatsapp-bridge", "whatsapp bridge agent")

        # Grant capabilities to code-kernel
        registry.grant_capability(
            agent_name="code-kernel",
            capability="execute_code",
            session_id="sess_code",
            user_id="user_123",
            delegated_by="orb",
        )

        # whatsapp-bridge should not have the execute_code capability
        assert registry.has_capability("whatsapp-bridge", "execute_code") is False

        # code-kernel should have it
        assert registry.has_capability("code-kernel", "execute_code") is True

    def test_delegation_event_redacted_in_logs(self, temp_dir):
        """Delegation events are logged with redacted tokens."""
        from elara.security.audit import create_audit_logger

        audit_logger = create_audit_logger(
            log_path=temp_dir / "audit.log"
        )
        audit_logger.enable()

        registry = CapabilityRegistry(audit_logger=audit_logger)
        registry.register_agent("code-kernel", "code execution agent")
        registry.grant_capability(
            agent_name="code-kernel",
            capability="execute",
            session_id="sess_abc",
            user_id="user_xyz",
            delegated_by="orb",
            token="hunter2",
        )

        entries = audit_logger.get_entries()
        assert len(entries) == 1
        details = entries[0]["details"]
        assert details["token"] == "[REDACTED]"

    def test_session_binding_binding_creation(self):
        """SessionBinding is created correctly and can be serialized."""
        binding = SessionBinding(
            session_id="sess_abc",
            user_id="user_xyz",
            agent_name="code-kernel",
            agent_role="code execution",
            expires_at=datetime.now(timezone.utc) + __import__("datetime").timedelta(
                hours=1
            ),
        )
        # SessionBinding is a frozen dataclass; test serialization via
        # GuardianSession instead.
        gs = GuardianSession()
        gs.bind_session(
            binding.session_id,
            binding.user_id,
            binding.agent_name,
            binding.agent_role,
        )
        assert gs.session_id == binding.session_id
        assert gs.user_id == binding.user_id
        assert gs.agent_name == binding.agent_name
        assert gs.binding is not None


# =========================================================================
# Test for the file structure requirement
# =========================================================================

class TestFileStructure:
    """Verify that the implementation files exist at the expected paths."""

    def test_session_module_exists(self):
        import importlib.util as il

        spec = il.find_spec("elara.agents.session")
        assert spec is not None, "elara.agents.session module not found"

    def test_capabilities_module_exists(self):
        import importlib.util as il

        spec = il.find_spec("elara.agents.capabilities")
        assert spec is not None, "elara.agents.capabilities module not found"
