"""Deterministic approval data classes for the ELARA execution path.

Provides `ToolApproval` (the execution-time approval token) and the helper
functions used to extract targets from tool arguments.

Imports
-------
ApprovalDecision is defined in approval_manager.py and re-exported here for
convenience. To avoid a circular import at module load time, the import is
deferred until after the ToolApproval dataclass is fully defined.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from elara.tools.approval_manager import ApprovalDecision  # noqa: F401


# ---------------------------------------------------------------------------
# ToolApproval — the token that authorises a single tool execution
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class ToolApproval:
    """An approval token that authorises a single tool execution.

    A ToolApproval is valid for execution only when it carries a valid
    ApprovalDecision from the deterministic ApprovalManager.
    """

    tool_name: str
    approved: bool = True
    approval_decision: Optional["ApprovalDecision"] = dataclasses.field(
        default=None,
        repr=False,
    )

    @property
    def is_deterministically_approved(self) -> bool:
        """True when this token carries a valid, non-consumed approval decision."""
        if self.approval_decision is None:
            return False
        return bool(
            self.approval_decision.execution_decision
            and self.approval_decision.request_id,
        )

    def __bool__(self) -> bool:
        """Backward-compatible truthiness: True when explicitly approved."""
        return self.approved and self.is_deterministically_approved


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def extract_target(arguments: dict, key: str = "path") -> str:
    """Extract a human-readable target identifier from tool arguments."""
    value = arguments.get(key)
    if value is None:
        return f"<no-{key}>"
    return str(value)
