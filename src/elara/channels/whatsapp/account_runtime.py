"""Per-account runtime state for isolated WhatsApp ingress.

This registry is deliberately not wired into the legacy singleton webhook yet.
Callers must construct a distinct ElaraCore and WhatsAppSettings per account
before registering them. The registry never accepts an owner ID from webhook
payloads; account selection is made only through the worker's secret token.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from elara.channels.whatsapp.approval_bridge import ApprovalBridge
from elara.channels.whatsapp.session_map import SessionMap


@dataclass
class WhatsAppAccountRuntime:
    """All mutable WhatsApp state belonging to exactly one ELARA account."""

    owner_key: str
    core: Any
    settings: Any
    sessions: SessionMap
    approvals: ApprovalBridge
    _history: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    _history_lock: threading.RLock = field(default_factory=threading.RLock)
    voice_engine: Any = None
    _voice_lock: threading.RLock = field(default_factory=threading.RLock)
    _message_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _message_results: dict[str, tuple[float, dict[str, Any]]] = field(default_factory=dict)

    def get_history(self, chat_id: str) -> list[tuple[str, str]]:
        with self._history_lock:
            return list(self._history.get(chat_id, ()))

    def add_history(self, chat_id: str, role: str, content: str, *, max_messages: int = 20) -> None:
        if role not in {"user", "assistant", "system"}:
            raise ValueError("Unsupported conversation role")
        if max_messages < 1:
            raise ValueError("max_messages must be positive")
        with self._history_lock:
            history = self._history.setdefault(chat_id, [])
            history.append((role, content))
            if len(history) > max_messages:
                del history[:-max_messages]


class WhatsAppAccountRuntimeRegistry:
    """Resolve worker secrets to isolated account runtime objects."""

    def __init__(self) -> None:
        self._runtimes: dict[str, WhatsAppAccountRuntime] = {}
        self._lock = threading.RLock()

    @staticmethod
    def owner_key(owner_id: str) -> str:
        owner = str(owner_id or "").strip()
        if not owner:
            raise ValueError("Authenticated owner_id is required")
        return hashlib.sha256(owner.encode("utf-8")).hexdigest()

    def register(self, owner_id: str, core: Any, settings: Any) -> WhatsAppAccountRuntime:
        """Register a separately constructed core/settings pair for one account."""
        owner_key = self.owner_key(owner_id)
        token = str(getattr(settings, "verify_token", "") or "")
        if not token:
            raise ValueError("Account WhatsApp verify_token is required")
        if core is None or not hasattr(core, "approval_manager"):
            raise ValueError("A valid account-specific ELARA core is required")

        with self._lock:
            if owner_key in self._runtimes:
                raise ValueError("WhatsApp account runtime already registered")
            if any(runtime.core is core for runtime in self._runtimes.values()):
                raise ValueError("ELARA core instance cannot be shared across accounts")
            if any(
                hmac.compare_digest(token, str(runtime.settings.verify_token))
                for runtime in self._runtimes.values()
            ):
                raise ValueError("WhatsApp verify_token must be unique per account")

            runtime = WhatsAppAccountRuntime(
                owner_key=owner_key,
                core=core,
                settings=settings,
                sessions=SessionMap(ttl_hours=int(getattr(settings, "session_ttl_hours", 24))),
                approvals=ApprovalBridge(core.approval_manager),
            )
            self._runtimes[owner_key] = runtime
            return runtime

    def resolve_verify_token(self, token: str) -> WhatsAppAccountRuntime | None:
        """Constant-time token lookup; returns no data for unknown credentials."""
        supplied = str(token or "")
        if not supplied:
            return None
        with self._lock:
            for runtime in self._runtimes.values():
                known = str(runtime.settings.verify_token)
                if hmac.compare_digest(supplied, known):
                    return runtime
        return None

    def get_for_owner(self, owner_id: str) -> WhatsAppAccountRuntime | None:
        owner_key = self.owner_key(owner_id)
        with self._lock:
            return self._runtimes.get(owner_key)

    def unregister(self, owner_id: str) -> bool:
        owner_key = self.owner_key(owner_id)
        with self._lock:
            return self._runtimes.pop(owner_key, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._runtimes.clear()

    @property
    def account_count(self) -> int:
        with self._lock:
            return len(self._runtimes)

class WhatsAppAccountService:
    """Provision and tear down a worker and isolated runtime as one account unit.

    This service is the integration boundary used by authenticated API routes.
    It deliberately does not accept an owner ID from WhatsApp webhook payloads;
    the owner is supplied by the verified API session during provisioning.
    """

    def __init__(self, base_settings, core_factory, *, worker_manager=None, registry=None):
        import asyncio
        from elara.channels.whatsapp.worker import WhatsAppWorkerManager

        self.base_settings = base_settings
        self.core_factory = core_factory
        self.worker_manager = worker_manager or WhatsAppWorkerManager(base_settings)
        self.registry = registry or WhatsAppAccountRuntimeRegistry()
        self._lifecycle_lock = asyncio.Lock()

    async def start_for_user(self, owner_id: str) -> bool:
        """Create the account's Core/runtime, then start its dedicated worker."""
        # Validate identity before touching worker resources.
        self.registry.owner_key(owner_id)
        async with self._lifecycle_lock:
            existing = self.registry.get_for_owner(owner_id)
            if existing is not None:
                return await self.worker_manager.start_for_user(owner_id)

            supervisor = self.worker_manager.get_or_create(owner_id)
            worker_config = supervisor.worker.config
            from dataclasses import replace

            account_settings = replace(
                self.base_settings,
                enabled=True,
                worker_host=worker_config.host,
                worker_port=worker_config.port,
                verify_token=worker_config.verify_token,
                access_token=worker_config.access_token,
                session_db=worker_config.session_db,
                media_dir=worker_config.media_dir,
            )
            try:
                core = self.core_factory(owner_id)
                self.registry.register(owner_id, core, account_settings)
                started = await self.worker_manager.start_for_user(owner_id)
                if not started:
                    self.registry.unregister(owner_id)
                    await self.worker_manager.stop_for_user(owner_id)
                    return False
                return True
            except Exception:
                self.registry.unregister(owner_id)
                await self.worker_manager.stop_for_user(owner_id)
                raise

    async def stop_for_user(self, owner_id: str) -> bool:
        """Atomically revoke webhook routing and stop the account's worker."""
        self.registry.owner_key(owner_id)
        async with self._lifecycle_lock:
            self.registry.unregister(owner_id)
            return await self.worker_manager.stop_for_user(owner_id)

    def status_for_user(self, owner_id: str) -> dict:
        """Expose only the status of the authenticated account's worker."""
        self.registry.owner_key(owner_id)
        return self.worker_manager.status_for_user(owner_id)

    def runtime_for_user(self, owner_id: str) -> WhatsAppAccountRuntime | None:
        """Return the private runtime for trusted server-side API handlers."""
        return self.registry.get_for_owner(owner_id)

    async def stop_all(self) -> None:
        """Revoke every webhook mapping and stop all account workers."""
        self.registry.clear()
        async with self._lifecycle_lock:
            await self.worker_manager.stop_all()

