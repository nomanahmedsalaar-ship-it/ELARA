"""
ELARA WhatsApp Channel Package.

Optional WhatsApp self-chat integration for ELARA. Heavy channel runtime
modules are imported lazily so core configuration does not require aiohttp,
neonize, or other optional channel dependencies.
"""
from __future__ import annotations

from importlib import import_module
from typing import Any

from elara.channels.whatsapp.config import WhatsAppSettings

_LAZY_EXPORTS = {
    "SessionMap": ("elara.channels.whatsapp.session_map", "SessionMap"),
    "SessionInfo": ("elara.channels.whatsapp.session_map", "SessionInfo"),
    "ApprovalBridge": ("elara.channels.whatsapp.approval_bridge", "ApprovalBridge"),
    "PendingApproval": ("elara.channels.whatsapp.approval_bridge", "PendingApproval"),
    "classify_response": ("elara.channels.whatsapp.approval_bridge", "classify_response"),
    "WorkerSupervisor": ("elara.channels.whatsapp.worker", "WorkerSupervisor"),
    "WorkerProcess": ("elara.channels.whatsapp.worker", "WorkerProcess"),
    "WhatsAppWorkerManager": ("elara.channels.whatsapp.worker", "WhatsAppWorkerManager"),
    "create_routes": ("elara.channels.whatsapp.webhook", "create_routes"),
}

__all__ = ["WhatsAppSettings", *_LAZY_EXPORTS]


def __getattr__(name: str) -> Any:
    """Load optional channel components only when explicitly requested."""
    try:
        module_name, attribute = _LAZY_EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
    value = getattr(import_module(module_name), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
