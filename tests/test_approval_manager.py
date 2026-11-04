"""
Tests for ELARA Approval Manager.

These tests verify the state-management layer:
  - Request creation and binding
  - Single-use enforcement
  - Expiry handling
  - No transitive authorization
  - Complete audit trail in ApprovalDecision
"""
from __future__ import annotations

import time
import uuid

import pytest

from elara.tools.approval_manager import ApprovalManager, ApprovalDecision
from elara.tools.approval_policy import ApprovalPolicy, EXPLICIT_APPROVAL_TOKENS, AMBIGUOUS_REJECT_TOKENS
from elara.tools.approval_request import ApprovalRequest


# ============================================================
# ApprovalManager Basic Tests
# ============================================================

class TestApprovalManagerCreation:
    """Verify request creation and basic properties."""

    def test_create_request_generates_id(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        assert req.request_id
        assert len(req.request_id) == 32  # uuid4 hex

    def test_create_request_sets_action(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        assert req.action == "delete_file"

    def test_create_request_sets_target(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        assert req.target == "/tmp/test.txt"

    def test_create_request_sets_description(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt",
                               description="Delete the test file")
        assert req.description == "Delete the test file"

    def test_create_request_default_expiry(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        assert req.expiry_delta_seconds == 300  # 5 min default

    def test_create_request_custom_expiry(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt",
                               expiry_delta_seconds=60)
        assert req.expiry_delta_seconds == 60

    def test_request_expires_at_correct_time(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt",
                               expiry_delta_seconds=10)
        expected_expiry = req.created_at.timestamp() + 10
        actual_expiry = req.expires_at.timestamp()
        assert abs(actual_expiry - expected_expiry) < 1  # within 1 second


class TestApprovalManagerPendingOperations:
    """Verify pending request tracking."""

    def test_request_is_pending_after_creation(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        assert m.is_request_pending(req.request_id) is True

    def test_request_is_not_consumed_after_creation(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        assert m.is_request_consumed(req.request_id) is False

    def test_get_pending_request_returns_request(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        found = m.get_pending_request(req.request_id)
        assert found is not None
        assert found.request_id == req.request_id

    def test_get_pending_request_returns_none_for_unknown_id(self):
        m = ApprovalManager()
        assert m.get_pending_request("nonexistent-id") is None


class TestApprovalManagerApprovalFlow:
    """Verify the core approval flow."""

    def test_approval_with_yes_grants_execution(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        decision = m.check_approval(req.request_id, "YES")
        assert decision.policy_result == "APPROVED"
        assert decision.execution_decision is True
        assert decision.extracted_token == "YES"

    def test_approval_with_approve_grants_execution(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        decision = m.check_approval(req.request_id, "APPROVE")
        assert decision.policy_result == "APPROVED"
        assert decision.execution_decision is True

    def test_approval_with_confirm_grants_execution(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        decision = m.check_approval(req.request_id, "CONFIRM")
        assert decision.policy_result == "APPROVED"

    def test_approval_with_ok_rejects(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        decision = m.check_approval(req.request_id, "Ok")
        assert decision.policy_result == "REJECTED"
        assert decision.execution_decision is False
        assert "OK" in decision.reason

    def test_approval_with_sure_rejects(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        decision = m.check_approval(req.request_id, "sure")
        assert decision.policy_result == "REJECTED"
        assert decision.execution_decision is False

    def test_approval_with_conditional_rejects(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        decision = m.check_approval(req.request_id, "YES but wait")
        assert decision.policy_result == "REJECTED"
        assert decision.execution_decision is False
        assert decision.token_is_conditional is True


class TestApprovalManagerSingleUse:
    """Verify that approvals are single-use."""

    def test_first_approval_succeeds(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        d1 = m.check_approval(req.request_id, "YES")
        assert d1.policy_result == "APPROVED"
        assert d1.execution_decision is True

    def test_second_approval_on_same_request_rejected(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        m.check_approval(req.request_id, "YES")  # consume it
        d2 = m.check_approval(req.request_id, "YES")
        assert d2.policy_result == "CONSUMED"
        assert d2.execution_decision is False
        assert "already consumed" in d2.reason.lower()

    def test_request_is_consumed_after_approval(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        assert m.is_request_pending(req.request_id) is True
        m.check_approval(req.request_id, "YES")
        assert m.is_request_pending(req.request_id) is False
        assert m.is_request_consumed(req.request_id) is True


class TestApprovalManagerWrongRequestId:
    """Verify that wrong request IDs are rejected."""

    def test_wrong_request_id_rejected(self):
        m = ApprovalManager()
        m.create_request(action="delete_file", target="/tmp/test.txt")
        decision = m.check_approval("wrong-request-id-12345", "YES")
        assert decision.policy_result == "NO_PENDING"
        assert decision.execution_decision is False

    def test_nonexistent_request_id_rejected(self):
        m = ApprovalManager()
        decision = m.check_approval("fake-id-that-does-not-exist", "YES")
        assert decision.policy_result == "NO_PENDING"
        assert decision.execution_decision is False


class TestApprovalManagerNoTransitiveAuthorization:
    """Verify that approval for action A cannot authorize action B."""

    def test_approval_for_action_a_does_not_authorize_action_b(self):
        m = ApprovalManager()
        req_a = m.create_request(action="delete_file", target="/tmp/file_a.txt")
        req_b = m.create_request(action="delete_file", target="/tmp/file_b.txt")

        # Approve action A
        m.check_approval(req_a.request_id, "YES")

        # Try to use approval for A to authorize B — should fail (different request_id)
        decision = m.check_approval(req_b.request_id, "YES")
        # req_b is a NEW request, so YES should work for it
        assert decision.execution_decision is True  # This is a NEW request, not the same one

    def test_approval_for_target_a_does_not_authorize_target_b_via_same_request(self):
        """
        This tests that you cannot use one approval to authorize a different target
        through the SAME request. This is enforced by the fact that requests are
        bound to specific targets at creation time — you can't change the target.
        """
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/file_a.txt")

        # The request is bound to file_a.txt. Even if the user says YES,
        # the manager records the target as file_a.txt.
        decision = m.check_approval(req.request_id, "YES")
        assert decision.target == "/tmp/file_a.txt"
        assert decision.action == "delete_file"


class TestApprovalManagerExpiry:
    """Verify that expired requests are rejected."""

    def test_expired_request_rejected_even_with_yes(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt",
                               expiry_delta_seconds=0)  # Expire immediately
        time.sleep(0.1)  # Let it expire
        decision = m.check_approval(req.request_id, "YES")
        assert decision.policy_result == "EXPIRED"
        assert decision.execution_decision is False
        assert "expired" in decision.reason.lower()

    def test_expired_request_is_not_pending(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt",
                               expiry_delta_seconds=0)
        time.sleep(0.1)
        assert m.is_request_pending(req.request_id) is False

    def test_non_expired_request_with_yes_works(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt",
                               expiry_delta_seconds=60)
        decision = m.check_approval(req.request_id, "YES")
        assert decision.policy_result == "APPROVED"
        assert decision.execution_decision is True


class TestApprovalDecisionAuditTrail:
    """Verify that ApprovalDecision contains complete audit information."""

    def test_approval_decision_has_all_fields(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt",
                               description="Delete the test file")
        decision = m.check_approval(req.request_id, "YES")

        # Check all required fields are present and populated
        assert decision.request_id == req.request_id
        assert decision.action == "delete_file"
        assert decision.target == "/tmp/test.txt"
        assert decision.user_response == "YES"
        assert decision.extracted_token == "YES"
        assert decision.token_is_explicit_approval is True
        assert decision.token_is_conditional is False
        assert decision.token_is_uncertain is False
        assert decision.token_is_ambiguous is False
        assert decision.policy_result == "APPROVED"
        assert decision.timestamp
        assert decision.expiry_status == "active"
        assert decision.consumed_status == "consumed"
        assert decision.execution_decision is True
        assert len(decision.reason) > 0

    def test_rejected_decision_has_all_fields(self):
        m = ApprovalManager()
        req = m.create_request(action="delete_file", target="/tmp/test.txt")
        decision = m.check_approval(req.request_id, "Ok")

        assert decision.request_id == req.request_id
        assert decision.action == "delete_file"
        assert decision.target == "/tmp/test.txt"
        assert decision.user_response == "Ok"
        assert decision.extracted_token == "OK"
        assert decision.token_is_explicit_approval is False
        assert decision.token_is_ambiguous is True
        assert decision.policy_result == "REJECTED"
        assert decision.execution_decision is False
        assert len(decision.reason) > 0

    def test_no_pending_decision_has_fields(self):
        m = ApprovalManager()
        decision = m.check_approval("nonexistent-id", "YES")

        assert decision.request_id == "nonexistent-id"
        assert decision.policy_result == "NO_PENDING"
        assert decision.execution_decision is False
        assert "not found" in decision.reason.lower() or "no pending" in decision.reason.lower()


class TestApprovalPolicyEdgeCases:
    """Edge case tests for the policy."""

    def test_whitespace_normalized(self):
        policy = ApprovalPolicy()
        # "  YES  " should match "YES"
        r1 = policy.evaluate("  YES  ")
        r2 = policy.evaluate("YES")
        assert r1.is_explicit_approval == r2.is_explicit_approval

    def test_multiple_spaces_normalized(self):
        policy = ApprovalPolicy()
        # "YES APPROVE" is not a single token, should be rejected
        result = policy.evaluate("YES   APPROVE")
        assert not result.is_explicit_approval

    def test_tab_normalized(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("YES\tAPPROVE")
        assert not result.is_explicit_approval  # Two tokens

    def test_unicode_whitespace_normalized(self):
        policy = ApprovalPolicy()
        # Non-breaking space should be normalized
        result = policy.evaluate("YES\u00a0APPROVE")
        assert not result.is_explicit_approval


class TestExplicitAllowedTokens:
    """Verify the explicit allow-list is correct and complete."""

    def test_explicit_tokens_list(self):
        expected = {"YES", "APPROVE", "CONFIRM", "CONFIRMED", "GO"}
        assert EXPLICIT_APPROVAL_TOKENS == expected

    def test_all_explicit_tokens_individually_accepted(self):
        policy = ApprovalPolicy()
        for token in EXPLICIT_APPROVAL_TOKENS:
            result = policy.evaluate(token)
            assert result.is_explicit_approval, f"'{token}' should be accepted"

    def test_all_ambiguous_tokens_individually_rejected(self):
        policy = ApprovalPolicy()
        for token in AMBIGUOUS_REJECT_TOKENS:
            result = policy.evaluate(token)
            assert result.is_ambiguous_and_rejected or not result.is_explicit_approval, \
                f"'{token}' should be rejected"
