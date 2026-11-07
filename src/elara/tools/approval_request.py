"""
ELARA Approval Request Model.

Represents a pending approval request bound to a specific action, target,
and time window. Immutable once created.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional


@dataclass(frozen=True)
class ApprovalRequest:
    """
    A pending approval request. Immutable and bound to a specific action/target.

    Attributes:
        request_id: Unique identifier for this request.
        action: The action type (e.g., 'delete_file', 'write_file', 'terminal').
        target: The specific resource targeted (file path, command, etc.).
        description: Human-readable description of what is being approved.
        created_at: When the request was created (UTC).
        expiry_delta_seconds: How long the request is valid (default 300 = 5 min).
        session_id: Session identifier for binding approvals to a session.
        user_id: User identifier for binding approvals to a user.
    """
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    action: str = ""
    target: str = ""
    description: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expiry_delta_seconds: int = 300  # 5 minutes default
    session_id: str = ""
    user_id: str = ""

    @property
    def expires_at(self) -> datetime:
        return self.created_at + timedelta(seconds=self.expiry_delta_seconds)

    @property
    def is_expired(self) -> bool:
        return datetime.now(timezone.utc) > self.expires_at

    def to_audit_dict(self) -> dict:
            return {
                "request_id": self.request_id,
                "action": self.action,
                "target": self.target,
                "description": self.description,
                "created_at": self.created_at.isoformat(),
                "expires_at": self.expires_at.isoformat(),
                "is_expired": self.is_expired,
                "session_id": self.session_id,
                "user_id": self.user_id,
            }
