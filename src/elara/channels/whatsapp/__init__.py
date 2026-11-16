"""
ELARA WhatsApp Channel Package.

Optional WhatsApp self-chat integration for ELARA.
"""
from elara.channels.whatsapp.config import WhatsAppSettings
from elara.channels.whatsapp.session_map import SessionMap, SessionInfo
from elara.channels.whatsapp.approval_bridge import (
    ApprovalBridge,
    PendingApproval,
    classify_response,
)
from elara.channels.whatsapp.worker import WorkerSupervisor, WorkerProcess
from elara.channels.whatsapp.webhook import create_routes

__all__ = [
    "WhatsAppSettings",
    "SessionMap",
    "SessionInfo",
    "ApprovalBridge",
    "PendingApproval",
    "classify_response",
    "WorkerSupervisor",
    "WorkerProcess",
    "create_routes",
]