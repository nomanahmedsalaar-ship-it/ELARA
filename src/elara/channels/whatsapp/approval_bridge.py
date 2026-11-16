"""
WhatsApp Approval Bridge for ELARA.

Maps WhatsApp "yes/no" replies to ELARA's ApprovalManager for pending tool approvals.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Dict

from elara.tools.approval_manager import ApprovalManager, ApprovalDecision
from elara.tools.approval_request import ApprovalRequest


@dataclass
class PendingApproval:
    """A pending approval request awaiting user response via WhatsApp."""
    request_id: str
    session_id: str
    user_id: str
    tool_name: str
    arguments: dict
    description: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    message_sent: bool = False


# Common affirmative/negative patterns (case-insensitive)
AFFIRMATIVE_PATTERNS = [
    r"^yes$", r"^y$", r"^yeah$", r"^yep$", r"^sure$", r"^ok$", r"^okay$",
    r"^approve$", r"^approved$", r"^allow$", r"^allow it$", r"^go ahead$",
    r"^do it$", r"^proceed$", r"^confirm$", r"^haan$", r"^han$", r"^jee$", r"^jii$", r"^approve it$",
    r"^theek$", r"^chalega$", r"^chalao$", r"^kar do$", r"^karo$", r"^thik$",
    r"^thek hai$", r"^haan bhai$", r"^haan ji$", r"^kardo$", r"^shuru karo$",
]

NEGATIVE_PATTERNS = [
    r"^no$", r"^n$", r"^nope$", r"^nah$", r"^deny$", r"^reject$", r"^block$",
    r"^cancel$", r"^stop$", r"^don't$", r"^dont$", r"^not$", r"^nahi$",
    r"^nahin$", r"^mat karo$", r"^mat karo$", r"^rok do$", r"^band$",
    r"^nahi bhai$", r"^nahi ji$", r"^mat$", r"^bas$", r"^chhod do$",
]

# Compile patterns
_AFFIRMATIVE_RE = [re.compile(p, re.IGNORECASE) for p in AFFIRMATIVE_PATTERNS]
_NEGATIVE_RE = [re.compile(p, re.IGNORECASE) for p in NEGATIVE_PATTERNS]


def classify_response(text: str) -> Optional[bool]:
    """
    Classify a user response as affirmative, negative, or ambiguous.
    
    Returns:
        True  - affirmative (approve)
        False - negative (deny)
        None  - ambiguous/unclear
    """
    text = text.strip()
    
    # Check affirmative
    for pattern in _AFFIRMATIVE_RE:
        if pattern.match(text):
            return True
    
    # Check negative
    for pattern in _NEGATIVE_RE:
        if pattern.match(text):
            return False
    
    return None


@dataclass
class ApprovalBridgeResult:
    """Result of checking a WhatsApp reply against pending approvals."""
    matched: bool
    decision: Optional[ApprovalDecision] = None
    pending: Optional[PendingApproval] = None
    reason: str = ""


class ApprovalBridge:
    """
    Bridges WhatsApp user replies to ELARA's ApprovalManager.
    
    Flow:
    1. ELARA needs approval → register_pending() stores PendingApproval
    2. WhatsApp sends approval request message to user
    3. User replies "yes"/"no" in WhatsApp
    4. check_reply() finds pending request for session/user
    5. Calls ApprovalManager.check_approval()
    6. Returns result for tool execution to proceed/block
    """
    
    def __init__(self, approval_manager: ApprovalManager):
        self._approval_manager = approval_manager
        self._pending: Dict[str, PendingApproval] = {}  # session_id -> PendingApproval
        self._by_request_id: Dict[str, str] = {}  # request_id -> session_id
        self._lock = threading.RLock()
    
    def register_pending(
        self,
        session_id: str,
        user_id: str,
        request_id: str,
        tool_name: str,
        arguments: dict,
        description: str = "",
    ) -> PendingApproval:
        """
        Register a new pending approval from ELARA core.
        
        Called when ElaraCore emits a tool decision requiring approval.
        """
        with self._lock:
            # Remove any existing pending for this session/user
            if session_id in self._pending:
                old = self._pending[session_id]
                self._by_request_id.pop(old.request_id, None)
            
            pending = PendingApproval(
                request_id=request_id,
                session_id=session_id,
                user_id=user_id,
                tool_name=tool_name,
                arguments=arguments,
                description=description,
            )
            
            self._pending[session_id] = pending
            self._by_request_id[request_id] = session_id
            
            return pending
    
    def check_reply(
        self,
        text: str,
        session_id: str,
        user_id: str,
    ) -> ApprovalBridgeResult:
        """
        Check a WhatsApp user reply against pending approvals.
        
        Args:
            text: Raw user message text
            session_id: ELARA session ID
            user_id: WhatsApp user ID (phone number)
            
        Returns:
            ApprovalBridgeResult with decision if matched
        """
        with self._lock:
            pending = self._pending.get(session_id)
            
            if not pending:
                return ApprovalBridgeResult(
                    matched=False,
                    reason="No pending approval for this session",
                )
            
            # Verify user_id matches (security)
            if pending.user_id != user_id:
                return ApprovalBridgeResult(
                    matched=False,
                    reason=f"User ID mismatch: expected {pending.user_id}, got {user_id}",
                    pending=pending,
                )
            
            # Classify the response
            classification = classify_response(text)
            
            if classification is None:
                return ApprovalBridgeResult(
                    matched=True,
                    decision=None,
                    pending=pending,
                    reason=f"Ambiguous response: '{text}'. Please reply 'yes' or 'no'.",
                )
            
            # Convert to approval token
            user_response = "yes" if classification else "no"
            
            # Call ApprovalManager
            decision = self._approval_manager.check_approval(
                request_id=pending.request_id,
                user_response=user_response,
            )
            
            # If approved or explicitly rejected, consume the pending
            if decision.execution_decision or decision.policy_result in ("REJECTED", "EXPIRED", "CONSUMED"):
                self._consume_pending(session_id)
            
            return ApprovalBridgeResult(
                matched=True,
                decision=decision,
                pending=pending,
                reason=f"Approval {'granted' if decision.execution_decision else 'denied'} for {pending.tool_name}",
            )
    
    def _consume_pending(self, session_id: str) -> bool:
        """Remove a pending approval after it's been decided."""
        pending = self._pending.pop(session_id, None)
        if pending:
            self._by_request_id.pop(pending.request_id, None)
            return True
        return False
    
    def get_pending(self, session_id: str, user_id: str) -> Optional[PendingApproval]:
        """Get pending approval for a session/user."""
        with self._lock:
            pending = self._pending.get(session_id)
            if pending and pending.user_id == user_id:
                return pending
            return None
    
    def get_pending_by_request_id(self, request_id: str) -> Optional[PendingApproval]:
        """Get pending approval by request ID."""
        with self._lock:
            session_id = self._by_request_id.get(request_id)
            if session_id:
                return self._pending.get(session_id)
            return None
    
    def list_pending(self) -> list[PendingApproval]:
        """List all pending approvals."""
        with self._lock:
            return list(self._pending.values())
    
    def clear_session(self, session_id: str) -> bool:
        """Clear pending approval for a session (e.g., on session expiry)."""
        with self._lock:
            return self._consume_pending(session_id)
    
    def format_approval_request(self, pending: PendingApproval) -> str:
        """Format a pending approval as a WhatsApp message."""
        args_str = ", ".join(f"{k}={v}" for k, v in pending.arguments.items())
        if len(args_str) > 200:
            args_str = args_str[:200] + "..."
        
        return (
            f"⚠️ *Approval Required*\n\n"
            f"Tool: `{pending.tool_name}`\n"
            f"Args: {args_str}\n"
            f"Description: {pending.description or 'No description'}\n\n"
            f"Reply *yes* to approve or *no* to deny."
        )


# Global instance
_global_approval_bridge: Optional[ApprovalBridge] = None
_bridge_lock = threading.Lock()


def get_approval_bridge(approval_manager: ApprovalManager) -> ApprovalBridge:
    """Get or create the global ApprovalBridge instance."""
    global _global_approval_bridge
    with _bridge_lock:
        if _global_approval_bridge is None:
            _global_approval_bridge = ApprovalBridge(approval_manager)
        return _global_approval_bridge


def reset_approval_bridge() -> None:
    """Reset the global ApprovalBridge (for testing)."""
    global _global_approval_bridge
    with _bridge_lock:
        _global_approval_bridge = None