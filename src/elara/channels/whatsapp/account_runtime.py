"""Per-account WhatsApp runtime and lifecycle service.

Each authenticated account receives a distinct ElaraCore, WhatsAppSettings,
worker process, session store, and message history. Webhook account selection
is based only on the worker's secret verification token, never a payload owner ID.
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

class WhatsAppAccountOptInStore:
    """Persist only accounts that explicitly enabled WhatsApp auto-start.

    The store contains account identifiers, never worker tokens. Worker access
    and verification tokens are regenerated on each server start; the Neonize
    session database remains in the account's private hashed directory.
    """

    def __init__(self, data_dir=None):
        import os
        import sqlite3
        from pathlib import Path

        root = Path(data_dir or os.environ.get("ELARA_DATA_DIR", "data")).expanduser()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            root.chmod(0o700)
        except OSError:
            pass
        self.path = root / "whatsapp_opt_ins.sqlite3"
        self._sqlite3 = sqlite3
        self._lock = threading.RLock()
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                """CREATE TABLE IF NOT EXISTS whatsapp_opt_ins (
                    owner_id TEXT PRIMARY KEY,
                    enabled_at INTEGER NOT NULL
                )"""
            )
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    from contextlib import contextmanager as _contextmanager

    @_contextmanager
    def _connect(self):
        db = self._sqlite3.connect(self.path, timeout=10)
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def enable(self, owner_id: str) -> None:
        owner = str(owner_id or "").strip().lower()
        if not owner:
            raise ValueError("Authenticated owner_id is required")
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO whatsapp_opt_ins(owner_id, enabled_at) VALUES (?, ?) "
                "ON CONFLICT(owner_id) DO UPDATE SET enabled_at=excluded.enabled_at",
                (owner, int(time.time())),
            )

    def disable(self, owner_id: str) -> None:
        owner = str(owner_id or "").strip().lower()
        if not owner:
            raise ValueError("Authenticated owner_id is required")
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM whatsapp_opt_ins WHERE owner_id=?", (owner,))

    def list_enabled(self) -> list[str]:
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT owner_id FROM whatsapp_opt_ins ORDER BY enabled_at"
            ).fetchall()
        return [str(row[0]) for row in rows]


def discover_whatsapp_opt_in_databases(*, cwd=None, environ=None):
    """Return existing opt-in DB candidates without opening or modifying them.

    The current store uses ELARA_DATA_DIR when set, otherwise the process-
    relative data directory. When the environment override is set, also
    report the old CWD-relative location so operators can inspect legacy data
    before any separately planned migration. This function never creates dirs,
    opens SQLite, merges records, or changes the active store path.
    """
    import os
    from pathlib import Path

    env = os.environ if environ is None else environ
    working_dir = Path.cwd() if cwd is None else Path(cwd)
    roots = []
    configured_root = str(env.get("ELARA_DATA_DIR", "") or "").strip()
    if configured_root:
        configured_path = Path(configured_root).expanduser()
        if not configured_path.is_absolute():
            configured_path = working_dir / configured_path
        roots.append(configured_path)
        roots.append(working_dir / "data")
    else:
        roots.append(working_dir / "data")

    found = []
    seen = set()
    for root in roots:
        candidate = (root / "whatsapp_opt_ins.sqlite3").resolve()
        key = str(candidate)
        if key not in seen and candidate.is_file():
            seen.add(key)
            found.append(candidate)
    return found


class WhatsAppAccountService:
    """Provision and tear down a worker and isolated runtime as one account unit.

    This service is the integration boundary used by authenticated API routes.
    It deliberately does not accept an owner ID from WhatsApp webhook payloads;
    the owner is supplied by the verified API session during provisioning.
    """

    def __init__(self, base_settings, core_factory, *, worker_manager=None, registry=None, opt_in_store=None):
        import asyncio
        from elara.channels.whatsapp.worker import WhatsAppWorkerManager

        self.base_settings = base_settings
        self.core_factory = core_factory
        self.worker_manager = worker_manager or WhatsAppWorkerManager(base_settings)
        self.registry = registry or WhatsAppAccountRuntimeRegistry()
        self.opt_in_store = opt_in_store or WhatsAppAccountOptInStore()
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
                self.opt_in_store.enable(owner_id)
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
            stopped = await self.worker_manager.stop_for_user(owner_id)
            self.opt_in_store.disable(owner_id)
            return stopped

    def status_for_user(self, owner_id: str) -> dict:
        """Expose only the status of the authenticated account's worker."""
        self.registry.owner_key(owner_id)
        return self.worker_manager.status_for_user(owner_id)

    def runtime_for_user(self, owner_id: str) -> WhatsAppAccountRuntime | None:
        """Return the private runtime for trusted server-side API handlers."""
        return self.registry.get_for_owner(owner_id)

    async def restore_opted_in_accounts(self, *, owner_validator=None) -> dict[str, int]:
        """Restart explicitly enabled workers, optionally checking account existence."""
        restored = 0
        failed = 0
        for owner_id in self.opt_in_store.list_enabled():
            try:
                if owner_validator is not None and not owner_validator(owner_id):
                    # A deleted account must never regain a background worker.
                    self.opt_in_store.disable(owner_id)
                    continue
                if await self.start_for_user(owner_id):
                    restored += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
        return {"restored": restored, "failed": failed}

    async def stop_all(self) -> None:
        """Stop processes on app shutdown without clearing explicit auto-start opt-ins."""
        self.registry.clear()
        async with self._lifecycle_lock:
            await self.worker_manager.stop_all()

