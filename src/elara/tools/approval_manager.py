"""
ELARA Approval Manager.

Manages the lifecycle of approval requests: creation, binding, consumption,
expiry, and enforcement. This is the state-management layer that pairs with
the deterministic ApprovalPolicy.

KEY PROPERTIES:
  - Each request is bound to an exact action and target
  - Requests are single-use (once consumed, cannot be reused)
  - Requests expire after a configurable window (default 5 min)
  - Approval for action A cannot authorize action B
  - Approval for target A cannot authorize target B
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Optional

from elara.tools.approval_policy import ApprovalPolicy, ApprovalTokenResult
from elara.tools.approval_request import ApprovalRequest


@dataclass
class ApprovalDecision:
    """
    The complete auditable result of an approval check.

    This is the record that must be produced for EVERY approval check,
    whether granted or rejected.
    """
    request_id: str
    action: str
    target: str
    user_response: str
    extracted_token: Optional[str]
    token_is_explicit_approval: bool
    token_is_conditional: bool
    token_is_uncertain: bool
    token_is_ambiguous: bool
    policy_result: str  # 'APPROVED', 'REJECTED', 'EXPIRED', 'CONSUMED', 'NO_PENDING', 'MISMATCH'
    timestamp: str
    expiry_status: str  # 'active', 'expired'
    consumed_status: str  # 'not_consumed', 'consumed'
    execution_decision: bool  # True = allow execution, False = block
    reason: str
    session_id: str = ""
    user_id: str = ""


class ApprovalManager:
    """
    Manages approval requests and enforces the approval policy.

    This is the enforcement point that pairs with ApprovalPolicy.
    It maintains state about pending requests and ensures:
      - Requests are bound to specific actions/targets
      - Requests are single-use
      - Requests expire
      - No transitive authorization
    """

    def __init__(self, policy: Optional[ApprovalPolicy] = None, expiry_delta_seconds: int = 300):
        """
        Initialize the approval manager.

        Args:
            policy: The ApprovalPolicy to use. If None, creates a default one.
            expiry_delta_seconds: Default expiry window in seconds (default 300 = 5 min).
        """
        self._policy = policy or ApprovalPolicy(expiry_delta_seconds=expiry_delta_seconds)
        self._expiry_delta_seconds = expiry_delta_seconds
        self._pending_requests: Dict[str, ApprovalRequest] = {}
        self._consumed_requests: Dict[str, ApprovalRequest] = {}
        self._lock = threading.Lock()

    def create_request(
        self,
        action: str,
        target: str,
        description: str = "",
        expiry_delta_seconds: Optional[int] = None,
        session_id: str = "",
        user_id: str = "",
    ) -> ApprovalRequest:
        """
        Create a new pending approval request.

        Args:
            action: The action type (e.g., 'delete_file', 'write_file', 'terminal').
            target: The specific resource targeted.
            description: Human-readable description.
            expiry_delta_seconds: Override the default expiry (None = use default).
            session_id: Session identifier for binding approvals to a session.
            user_id: User identifier for binding approvals to a user.

        Returns:
            A new ApprovalRequest that is pending.
        """
        delta = expiry_delta_seconds if expiry_delta_seconds is not None else self._expiry_delta_seconds
        request = ApprovalRequest(
            action=action,
            target=target,
            description=description,
            expiry_delta_seconds=delta,
            session_id=session_id,
            user_id=user_id,
        )
        with self._lock:
            self._pending_requests[request.request_id] = request
        return request

    def get_pending_request(self, request_id: str) -> Optional[ApprovalRequest]:
        """
        Get a request by ID. Returns the request even if expired,
        but returns None if the request was consumed.
        """
        with self._lock:
            request = self._pending_requests.get(request_id)
            if request is None:
                return None
            # Don't return consumed requests — they're in _consumed_requests
            if request_id in self._consumed_requests:
                return None
            return request  # May be expired, caller must check

    def list_pending_requests(self) -> list[ApprovalRequest]:
        """
        List all currently pending (not consumed, not expired) requests.

        Returns:
            List of ApprovalRequest objects.
        """
        with self._lock:
            now = datetime.now(timezone.utc)
            return [
                req for req in self._pending_requests.values()
                if not req.is_expired
            ]

    def check_approval(
        self,
        request_id: str,
        user_response: str,
    ) -> ApprovalDecision:
        """
        Check a user response against a pending approval request.

        This is the PRIMARY enforcement function. It must be called before
        executing any action that requires approval.

        Args:
            request_id: The ID of the pending approval request.
            user_response: The raw user response text.

        Returns:
            ApprovalDecision with complete audit trail.
        """
        timestamp = datetime.now(timezone.utc).isoformat()

        # Step 1: Find the pending request
        request = self.get_pending_request(request_id)

        if request is None:
            # No pending request found — check if it was consumed
            with self._lock:
                if request_id in self._consumed_requests:
                    consumed_req = self._consumed_requests[request_id]
                    # Evaluate the user_response to classify the token,
                    # even though the request is already consumed.
                    policy_result = self._policy.evaluate(user_response)
                    return ApprovalDecision(
                        request_id=request_id,
                        action=consumed_req.action,
                        target=consumed_req.target,
                        user_response=user_response,
                        extracted_token=policy_result.token,
                        token_is_explicit_approval=policy_result.is_explicit_approval,
                        token_is_conditional=policy_result.contains_conditional_marker,
                        token_is_uncertain=policy_result.contains_uncertain_marker,
                        token_is_ambiguous=policy_result.is_ambiguous_and_rejected,
                        policy_result="CONSUMED",
                        timestamp=timestamp,
                        expiry_status="active" if not consumed_req.is_expired else "expired",
                        consumed_status="consumed",
                        execution_decision=False,
                        reason=f"Request {request_id} was already consumed",
                        session_id=consumed_req.session_id,
                        user_id=consumed_req.user_id,
                    )

            # Not found and not consumed — could be invalid ID or expired
            # Check if it's expired by looking through all requests
            reason = self._describe_missing_request(request_id)
            return ApprovalDecision(
                request_id=request_id,
                action="",
                target="",
                user_response=user_response,
                extracted_token=None,
                token_is_explicit_approval=False,
                token_is_conditional=False,
                token_is_uncertain=False,
                token_is_ambiguous=True,
                policy_result="NO_PENDING",
                timestamp=timestamp,
                expiry_status="unknown",
                consumed_status="unknown",
                execution_decision=False,
                reason=reason,
                session_id="",
                user_id="",
            )

        # Step 2: Check if request is expired
        if request.is_expired:
            policy_result = self._policy.evaluate(user_response)
            return ApprovalDecision(
                request_id=request.request_id,
                action=request.action,
                target=request.target,
                user_response=user_response,
                extracted_token=policy_result.token,
                token_is_explicit_approval=policy_result.is_explicit_approval,
                token_is_conditional=policy_result.contains_conditional_marker,
                token_is_uncertain=policy_result.contains_uncertain_marker,
                token_is_ambiguous=policy_result.is_ambiguous_and_rejected,
                policy_result="EXPIRED",
                timestamp=timestamp,
                expiry_status="expired",
                consumed_status="not_consumed",
                execution_decision=False,
                reason=f"Request {request_id} has expired (created {request.created_at.isoformat()}, expires {request.expires_at.isoformat()})",
                session_id=request.session_id,
                user_id=request.user_id,
            )

        # Step 3: Evaluate the user response against the policy
        policy_result = self._policy.evaluate(user_response)

        # Step 4: Check if policy says NO
        if not policy_result.is_explicit_approval or policy_result.contains_conditional_marker:
            return ApprovalDecision(
                request_id=request.request_id,
                action=request.action,
                target=request.target,
                user_response=user_response,
                extracted_token=policy_result.token,
                token_is_explicit_approval=policy_result.is_explicit_approval,
                token_is_conditional=policy_result.contains_conditional_marker,
                token_is_uncertain=policy_result.contains_uncertain_marker,
                token_is_ambiguous=policy_result.is_ambiguous_and_rejected,
                policy_result="REJECTED",
                timestamp=timestamp,
                expiry_status="active",
                consumed_status="not_consumed",
                execution_decision=False,
                reason=self._policy.get_rejection_reason(user_response),
                session_id=request.session_id,
                user_id=request.user_id,
            )

        # Step 5: Policy says YES — check if action/target match
        # (This is enforced by the caller, but we record it here)
        # The policy only checks the TOKEN, not the action/target binding.
        # The caller (execution layer) must verify action/target match.

        # Step 6: Mark as consumed (single-use)
        with self._lock:
            # Re-verify request still pending (not consumed by another thread)
            if request.request_id not in self._pending_requests:
                return ApprovalDecision(
                    request_id=request.request_id,
                    action=request.action,
                    target=request.target,
                    user_response=user_response,
                    extracted_token=policy_result.token,
                    token_is_explicit_approval=True,
                    token_is_conditional=False,
                    token_is_uncertain=False,
                    token_is_ambiguous=False,
                    policy_result="CONSUMED",
                    timestamp=timestamp,
                    expiry_status="active",
                    consumed_status="consumed",
                    execution_decision=False,
                    reason=f"Request {request_id} was already consumed by another action",
                    session_id=request.session_id,
                    user_id=request.user_id,
                )

            # Move from pending to consumed
            del self._pending_requests[request.request_id]
            self._consumed_requests[request.request_id] = request

        return ApprovalDecision(
            request_id=request.request_id,
            action=request.action,
            target=request.target,
            user_response=user_response,
            extracted_token=policy_result.token,
            token_is_explicit_approval=True,
            token_is_conditional=False,
            token_is_uncertain=False,
            token_is_ambiguous=False,
            policy_result="APPROVED",
            timestamp=timestamp,
            expiry_status="active",
            consumed_status="consumed",
            execution_decision=True,
            reason=f"Explicit approval '{policy_result.token}' granted for '{request.action}' on '{request.target}'",
            session_id=request.session_id,
            user_id=request.user_id,
        )

    def is_request_consumed(self, request_id: str) -> bool:
        """Check if a request has already been consumed."""
        with self._lock:
            return request_id in self._consumed_requests

    def is_request_pending(self, request_id: str) -> bool:
        """Check if a request is still pending (not consumed, not expired)."""
        with self._lock:
            request = self._pending_requests.get(request_id)
            if request is None:
                return False
            return not request.is_expired

    def _describe_missing_request(self, request_id: str) -> str:
        """Describe why a request was not found."""
        with self._lock:
            if request_id in self._consumed_requests:
                return f"Request {request_id} was already consumed"
            return f"No pending request found for ID '{request_id}'. It may be invalid, expired, or already consumed."


def build_tool_approval(
    tool_name: str,
    decision: ApprovalDecision,
) -> ToolApproval:
    """Construct a ToolApproval from an ApprovalDecision."""
    from elara.tools.approval import ToolApproval

    return ToolApproval(
        tool_name=tool_name,
        approved=True,
        approval_decision=decision,
    )


__all__ = ["ApprovalManager", "ApprovalDecision", "build_tool_approval"]