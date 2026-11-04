"""
Tests for ELARA Deterministic Approval Policy.

These tests verify that the approval policy correctly:
  - Accepts only explicit approval tokens (YES, APPROVE, CONFIRM, CONFIRMED, GO)
  - Rejects all ambiguous responses (Ok, okay, sure, fine, etc.)
  - Rejects conditional/mixed responses
  - Fails closed on any uncertainty

Run with: pytest tests/test_approval_policy.py -v
"""
from __future__ import annotations

import pytest

from elara.tools.approval_policy import (
    extract_approval_token,
    is_approval_granted,
    ApprovalPolicy,
    EXPLICIT_APPROVAL_TOKENS,
    AMBIGUOUS_REJECT_TOKENS,
)


# ============================================================
# Token Classification Tests
# ============================================================

class TestExplicitApprovalTokens:
    """Verify that explicit approval tokens are accepted."""

    @pytest.mark.parametrize("token", sorted(EXPLICIT_APPROVAL_TOKENS))
    def test_explicit_token_accepted(self, token: str):
        """Each explicit token should be recognized as approval."""
        policy = ApprovalPolicy()
        result = policy.evaluate(token)
        assert result.is_explicit_approval, f"'{token}' should be explicit approval"
        assert not result.is_ambiguous_and_rejected, f"'{token}' should not be ambiguous"
        assert not result.contains_conditional_marker, f"'{token}' should not be conditional"
        assert result.token == token.upper()

    def test_yes_accepted(self):
        assert is_approval_granted("YES") is True
        assert is_approval_granted("yes") is True
        assert is_approval_granted("  YES  ") is True

    def test_approve_accepted(self):
        assert is_approval_granted("APPROVE") is True
        assert is_approval_granted("approve") is True

    def test_confirm_accepted(self):
        assert is_approval_granted("CONFIRM") is True
        assert is_approval_granted("confirm") is True

    def test_confirmed_accepted(self):
        assert is_approval_granted("CONFIRMED") is True
        assert is_approval_granted("confirmed") is True

    def test_go_accepted(self):
        assert is_approval_granted("GO") is True
        assert is_approval_granted("go") is True


class TestAmbiguousResponsesRejected:
    """Verify that ambiguous responses are rejected."""

    @pytest.mark.parametrize("response", sorted(AMBIGUOUS_REJECT_TOKENS))
    def test_ambiguous_token_rejected(self, response: str):
        """Each ambiguous token should be rejected."""
        policy = ApprovalPolicy()
        result = policy.evaluate(response)
        assert (result.is_ambiguous_and_rejected or result.contains_uncertain_marker or
                result.contains_conditional_marker), \
            f"'{response}' should be rejected"
        assert not result.is_explicit_approval, f"'{response}' should NOT be explicit approval"

    def test_ok_rejected(self):
        assert is_approval_granted("OK") is False
        assert is_approval_granted("ok") is False
        assert is_approval_granted("Okay") is False

    def test_okay_rejected(self):
        assert is_approval_granted("OKAY") is False
        assert is_approval_granted("okay") is False

    def test_sure_rejected(self):
        assert is_approval_granted("SURE") is False
        assert is_approval_granted("sure") is False

    def test_fine_rejected(self):
        assert is_approval_granted("FINE") is False
        assert is_approval_granted("fine") is False

    def test_go_ahead_rejected(self):
        assert is_approval_granted("GO AHEAD") is False
        assert is_approval_granted("go ahead") is False

    def test_do_it_rejected(self):
        assert is_approval_granted("DO IT") is False
        assert is_approval_granted("do it") is False

    def test_yes_please_rejected(self):
        assert is_approval_granted("YES PLEASE") is False
        assert is_approval_granted("yes please") is False

    def test_yeah_rejected(self):
        assert is_approval_granted("YEAH") is False
        assert is_approval_granted("yeah") is False

    def test_yep_rejected(self):
        assert is_approval_granted("YEP") is False
        assert is_approval_granted("yep") is False

    def test_yup_rejected(self):
        assert is_approval_granted("YUP") is False
        assert is_approval_granted("yup") is False

    def test_sounds_good_rejected(self):
        assert is_approval_granted("SOUNDS GOOD") is False
        assert is_approval_granted("sounds good") is False

    def test_looks_good_rejected(self):
        assert is_approval_granted("LOOKS GOOD") is False
        assert is_approval_granted("looks good") is False

    def test_maybe_rejected(self):
        assert is_approval_granted("MAYBE") is False
        assert is_approval_granted("maybe") is False

    def test_i_guess_rejected(self):
        assert is_approval_granted("I GUESS") is False
        assert is_approval_granted("i guess") is False


class TestConditionalResponsesRejected:
    """Verify that conditional/mixed responses are rejected."""

    def test_yes_but_wait_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("YES but wait")
        assert result.contains_conditional_marker, "Should detect 'but'"
        assert not result.is_explicit_approval

    def test_yes_maybe_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("yes, maybe")
        assert result.contains_uncertain_marker, "Should detect 'maybe'"
        assert not result.is_explicit_approval

    def test_confirm_if_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("confirm if...")
        assert result.contains_conditional_marker, "Should detect 'if'"
        assert not result.is_explicit_approval

    def test_go_but_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("go, but...")
        assert result.contains_conditional_marker, "Should detect 'but'"
        assert not result.is_explicit_approval

    def test_yes_but_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("Yes, but...")
        assert result.contains_conditional_marker
        assert not result.is_explicit_approval

    def test_approve_but_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("APPROVE but wait")
        assert result.contains_conditional_marker
        assert not result.is_explicit_approval

    def test_confirmed_if_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("CONFIRMED if you want")
        assert result.contains_conditional_marker
        assert not result.is_explicit_approval


class TestEmptyAndUnknownResponsesRejected:
    """Verify that empty and unknown responses are rejected."""

    def test_empty_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("")
        assert result.is_ambiguous_and_rejected
        assert not result.is_explicit_approval

    def test_whitespace_only_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate("   ")
        assert result.is_ambiguous_and_rejected

    def test_none_response_rejected(self):
        policy = ApprovalPolicy()
        result = policy.evaluate(None)
        assert result.is_ambiguous_and_rejected

    def test_random_sentence_rejected(self):
        """A sentence like 'I authorize this' should be rejected."""
        policy = ApprovalPolicy()
        result = policy.evaluate("I authorize this action")
        assert not result.is_explicit_approval
        assert result.is_ambiguous_and_rejected


class TestPolicyDeterminism:
    """Verify that the policy is deterministic."""

    def test_same_input_same_output(self):
        policy = ApprovalPolicy()
        result1 = policy.evaluate("YES")
        result2 = policy.evaluate("YES")
        assert result1 == result2

    def test_case_insensitivity(self):
        policy = ApprovalPolicy()
        for token in EXPLICIT_APPROVAL_TOKENS:
            r1 = policy.evaluate(token)
            r2 = policy.evaluate(token.lower())
            assert r1.is_explicit_approval == r2.is_explicit_approval


class TestPolicyRejectionReason:
    """Verify that rejection reasons are informative."""

    def test_ok_rejection_reason(self):
        policy = ApprovalPolicy()
        reason = policy.get_rejection_reason("Ok")
        assert "OK" in reason
        assert "explicit approval" in reason.lower()

    def test_conditional_rejection_reason(self):
        policy = ApprovalPolicy()
        reason = policy.get_rejection_reason("YES but wait")
        assert "conditional" in reason.lower()

    def test_empty_rejection_reason(self):
        policy = ApprovalPolicy()
        reason = policy.get_rejection_reason("")
        assert "empty" in reason.lower() or "no approval" in reason.lower()
