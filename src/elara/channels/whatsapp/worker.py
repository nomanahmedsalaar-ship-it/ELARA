"""
WhatsApp Worker Supervisor for ELARA.

Manages the neonize worker subprocess lifecycle:
- Spawns the worker process
- Monitors health via HTTP endpoint
- Auto-restarts on failure
- Graceful shutdown
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import socket
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional

import aiohttp

from elara.channels.whatsapp.config import WhatsAppSettings

logger = logging.getLogger("elara.whatsapp.worker")


def constant_time_token_matches(supplied: str, expected: str) -> bool:
    """Compare bearer tokens without leaking matching-prefix timing."""
    try:
        supplied_bytes = str(supplied or "").encode("utf-8")
        expected_bytes = str(expected or "").encode("utf-8")
        return bool(expected_bytes) and hmac.compare_digest(supplied_bytes, expected_bytes)
    except (TypeError, UnicodeError):
        return False


@dataclass
class WorkerConfig:
    """Configuration for the neonize worker."""
    host: str = "127.0.0.1"
    port: int = 8081
    access_token: str = ""
    verify_token: str = ""
    session_db: Path = Path("~/.elara/whatsapp/session.db").expanduser()
    media_dir: Path = Path("~/.elara/whatsapp/media").expanduser()
    log_level: str = "INFO"


class WorkerProcess:
    """Manages a single neonize worker subprocess."""
    
    def __init__(self, config: WorkerConfig):
        self.config = config
        self._process: Optional[subprocess.Popen] = None
        self._process_lock = threading.RLock()
        self._start_time: float = 0
        self._restart_count: int = 0
        self._max_restarts: int = 5
        self._restart_window: int = 60  # seconds
        self._last_restart: float = 0
    
    @property
    def is_running(self) -> bool:
        with self._process_lock:
            if self._process is None:
                return False
            return self._process.poll() is None
    
    @property
    def pid(self) -> Optional[int]:
        with self._process_lock:
            return self._process.pid if self._process else None
    
    @property
    def uptime(self) -> float:
        if self._start_time == 0:
            return 0
        return time.time() - self._start_time
    
    @property
    def base_url(self) -> str:
        return f"http://{self.config.host}:{self.config.port}"
    
    @property
    def health_url(self) -> str:
        return f"{self.base_url}/health"
    
    @property
    def send_url(self) -> str:
        return f"{self.base_url}/send"
    
    @property
    def media_url(self) -> str:
        return f"{self.base_url}/send-media"
    
    @property
    def events_url(self) -> str:
        return f"{self.base_url}/events"
    
    def start(self) -> bool:
        """Start the worker process."""
        with self._process_lock:
            if self.is_running:
                logger.warning("Worker already running (pid=%d)", self.pid)
                return True
            
            # Use ELARA venv python explicitly to ensure correct protobuf version
            # worker.py is at src/elara/channels/whatsapp/worker.py, project root is 5 levels up
            project_root = Path(__file__).resolve().parent.parent.parent.parent.parent
            elara_python = project_root / ".venv" / "bin" / "python"
            if not elara_python.exists():
                elara_python = Path(sys.executable)  # fallback
            
            # Prepare environment
            env = os.environ.copy()
            # Ensure ELARA venv protobuf takes precedence over HERMES venv
            elara_site_packages = project_root / ".venv" / "lib" / "python3.14" / "site-packages"
            env["PYTHONPATH"] = str(elara_site_packages) + os.pathsep + env.get("PYTHONPATH", "")
            env.update({
                "NEONIZE_SESSION_DB": str(self.config.session_db),
                "NEONIZE_MEDIA_DIR": str(self.config.media_dir),
                "NEONIZE_HOST": self.config.host,
                "NEONIZE_PORT": str(self.config.port),
                "NEONIZE_ACCESS_TOKEN": self.config.access_token,
                "NEONIZE_VERIFY_TOKEN": self.config.verify_token,
                "NEONIZE_LOG_LEVEL": self.config.log_level,
                "PYTHONUNBUFFERED": "1",
            })
            
            # Worker script path
            worker_script = Path(__file__).parent / "worker_main.py"
            if not worker_script.exists():
                logger.error("Worker script not found: %s", worker_script)
                return False
            
            # Ensure directories exist
            self.config.session_db.parent.mkdir(parents=True, exist_ok=True)
            self.config.media_dir.mkdir(parents=True, exist_ok=True)
            
            logger.info("Starting neonize worker on %s:%d", self.config.host, self.config.port)
            
            try:
                self._process = subprocess.Popen(
                    [str(elara_python), str(worker_script)],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    start_new_session=True,  # Process group leader for clean kill
                )
                self._start_time = time.time()
                self._restart_count += 1
                self._last_restart = time.time()
                
                # Start log reader thread
                threading.Thread(
                    target=self._read_logs,
                    daemon=True,
                    name=f"whatsapp-worker-logs-{self.pid}",
                ).start()
                
                logger.info("Worker started (pid=%d)", self.pid)
                return True
                
            except Exception as e:
                logger.error("Failed to start worker: %s", e)
                self._process = None
                return False
    
    def _read_logs(self) -> None:
        """Read and log worker stdout/stderr."""
        with self._process_lock:
            process = self._process
        
        if not process or not process.stdout:
            return
        
        for line in process.stdout:
            line = line.rstrip()
            if line:
                logger.debug("[worker:%d] %s", self.pid or 0, line)
    
    def stop(self, timeout: float = 10.0) -> bool:
        """Stop the worker process gracefully."""
        with self._process_lock:
            process = self._process
            self._process = None
        
        if not process:
            return True
        
        logger.info("Stopping worker (pid=%d)...", process.pid)
        
        try:
            # Send SIGTERM to process group
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        except Exception:
            try:
                process.terminate()
            except Exception:
                pass
        
        # Wait for graceful shutdown
        try:
            process.wait(timeout=timeout)
            logger.info("Worker stopped gracefully")
            return True
        except subprocess.TimeoutExpired:
            logger.warning("Worker did not stop gracefully, forcing kill")
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass
            process.wait(timeout=5)
            return False
    
    async def health_check(self) -> dict:
        """Check worker health via HTTP."""
        if not self.is_running:
            return {"healthy": False, "reason": "process_dead", "pid": self.pid}
        
        try:
            timeout = aiohttp.ClientTimeout(total=5)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                headers = {"Authorization": f"Bearer {self.config.access_token}"}
                async with session.get(self.health_url, headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return {
                            "healthy": True,
                            "pid": self.pid,
                            "uptime": self.uptime,
                            "worker_info": data,
                        }
                    else:
                        return {
                            "healthy": False,
                            "reason": f"http_{resp.status}",
                            "pid": self.pid,
                        }
        except asyncio.TimeoutError:
            return {"healthy": False, "reason": "timeout", "pid": self.pid}
        except aiohttp.ClientConnectorError:
            return {"healthy": False, "reason": "connection_refused", "pid": self.pid}
        except Exception as e:
            return {"healthy": False, "reason": f"error: {e}", "pid": self.pid}
    
    def should_restart(self) -> bool:
        """Check if worker should be restarted (not too many recent restarts)."""
        now = time.time()
        if now - self._last_restart > self._restart_window:
            self._restart_count = 0
        return self._restart_count < self._max_restarts


class WorkerSupervisor:
    """
    Supervises the neonize worker process with:
    - Automatic startup
    - Periodic health checks
    - Auto-restart on failure
    - Graceful shutdown
    """
    
    def __init__(self, settings: WhatsAppSettings):
        config = WorkerConfig(
            host=settings.worker_host,
            port=settings.worker_port,
            access_token=settings.access_token,
            verify_token=settings.verify_token,
            session_db=settings.session_db,
            media_dir=settings.media_dir,
            log_level="INFO",
        )
        self.worker = WorkerProcess(config)
        self._running = False
        self._monitor_task: Optional[asyncio.Task] = None
        self._health_check_interval = settings.health_check_interval_seconds
        self._callbacks: dict[str, list] = {
            "on_start": [],
            "on_stop": [],
            "on_restart": [],
            "on_health_change": [],
        }
        self._last_health: Optional[dict] = None
    
    def add_callback(self, event: str, callback) -> None:
        """Register a callback for supervisor events."""
        if event in self._callbacks:
            self._callbacks[event].append(callback)
    
    def _fire_callbacks(self, event: str, *args, **kwargs) -> None:
        """Fire all callbacks for an event."""
        for callback in self._callbacks.get(event, []):
            try:
                callback(*args, **kwargs)
            except Exception as e:
                logger.error("Callback %s for %s failed: %s", callback, event, e)
    
    async def start(self) -> bool:
        """Start the supervisor and worker."""
        if self._running:
            return True
        
        self._running = True
        success = self.worker.start()
        
        if success:
            self._fire_callbacks("on_start")
            self._monitor_task = asyncio.create_task(self._monitor_loop())
        else:
            self._running = False
        
        return success
    
    async def stop(self) -> None:
        """Stop the supervisor and worker."""
        self._running = False
        
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
            self._monitor_task = None
        
        self.worker.stop()
        self._fire_callbacks("on_stop")
    
    async def _monitor_loop(self) -> None:
            """Main monitoring loop."""
            grace_period = 60  # seconds to allow worker to start up and connect
            start_time = time.time()
            while self._running:
                try:
                    previous_health = self._last_health
                    health = await self.worker.health_check()

                    # During grace period, accept "starting" as healthy
                    in_grace = (time.time() - start_time) < grace_period
                    worker_info = health.get("worker_info", {})
                    is_starting = worker_info.get("status") == "starting"
                
                    is_healthy = health.get("healthy", False)
                    if in_grace and is_starting:
                        is_healthy = True
                        health["healthy"] = True
                        health["reason"] = "starting_grace"

                    # A live HTTP worker can still have a dead WhatsApp link.
                    # worker_main grants Neonize 120 seconds to reconnect first;
                    # only the explicit terminal state triggers process recovery.
                    connection_state = worker_info.get("connection_state")
                    if is_healthy and connection_state == "disconnected":
                        is_healthy = False
                        health["healthy"] = False
                        health["reason"] = "whatsapp_disconnected"

                    if not is_healthy:
                        logger.warning("Worker unhealthy: %s", health.get("reason"))
                        self._fire_callbacks("on_health_change", health)

                        if self.worker.should_restart():
                            logger.info("Restarting worker...")
                            self._fire_callbacks("on_restart")
                            self.worker.stop()
                            await asyncio.sleep(2)
                            restarted = self.worker.start()
                            if not restarted:
                                health = {
                                    "healthy": False,
                                    "reason": "restart_failed",
                                    "pid": self.worker.pid,
                                }
                                self._last_health = health
                                self._fire_callbacks("on_health_change", health)
                        else:
                            logger.error("Max restarts exceeded, stopping supervisor")
                            self._running = False
                            self._last_health = health
                            break
                    else:
                        # Notify listeners when an unhealthy worker recovers.
                        if previous_health and not previous_health.get("healthy", True):
                            self._fire_callbacks("on_health_change", health)

                    self._last_health = health

                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.error("Monitor loop error: %s", e)

                await asyncio.sleep(self._health_check_interval)
    
    @property
    def is_healthy(self) -> bool:
        """Check if worker is currently healthy."""
        return self._last_health.get("healthy", False) if self._last_health else False
    
    @property
    def status(self) -> dict:
        """Get supervisor status."""
        return {
            "running": self._running,
            "worker": {
                "running": self.worker.is_running,
                "pid": self.worker.pid,
                "uptime": self.worker.uptime,
                "restart_count": self.worker._restart_count,
            },
            "health": self._last_health,
        }


class WhatsAppWorkerManager:
    """Own one isolated neonize worker per authenticated ELARA account."""

    def __init__(self, settings: WhatsAppSettings, *, port_attempts: int = 512):
        self.settings = settings
        self.port_attempts = max(1, int(port_attempts))
        self._workers: dict[str, WorkerSupervisor] = {}
        # Verification tokens map only to opaque owner keys, never raw account IDs.
        self._verify_token_owners: dict[str, str] = {}
        self._lock = threading.RLock()
        self._allocated_ports: set[int] = set()
        self._root = settings.session_db.parent / "users"

    @staticmethod
    def _owner_key(owner_id: str) -> str:
        owner = str(owner_id or "").strip()
        if not owner:
            raise ValueError("Authenticated owner_id is required")
        return hashlib.sha256(owner.encode("utf-8")).hexdigest()

    def _allocate_port(self) -> int:
        start = max(1024, min(int(self.settings.worker_port), 65535))
        port_count = 65535 - 1024 + 1
        for offset in range(self.port_attempts):
            port = 1024 + ((start - 1024 + offset) % port_count)
            if port in self._allocated_ports:
                continue
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    probe.bind((self.settings.worker_host, port))
                except OSError:
                    continue
            self._allocated_ports.add(port)
            return port
        raise RuntimeError("No available WhatsApp worker port in allocation range")

    def get_or_create(self, owner_id: str) -> WorkerSupervisor:
        """Return the account's isolated supervisor without starting it."""
        owner_key = self._owner_key(owner_id)
        with self._lock:
            existing = self._workers.get(owner_key)
            if existing is not None:
                return existing

            account_dir = self._root / owner_key
            port = self._allocate_port()
            account_settings = replace(
                self.settings,
                worker_port=port,
                session_db=account_dir / "session.db",
                media_dir=account_dir / "media",
                access_token=secrets.token_urlsafe(48),
                verify_token=secrets.token_urlsafe(48),
            )
            try:
                supervisor = WorkerSupervisor(account_settings)
            except Exception:
                self._allocated_ports.discard(port)
                raise
            self._workers[owner_key] = supervisor
            self._verify_token_owners[account_settings.verify_token] = owner_key
            return supervisor

    def resolve_verify_token(self, token: str) -> tuple[str, WorkerSupervisor] | None:
        """Resolve an internal worker token to its opaque owner key and supervisor.

        Comparisons are constant-time. Callers must not log or return the token.
        """
        supplied = str(token or "")
        if not supplied:
            return None
        with self._lock:
            for known_token, owner_key in self._verify_token_owners.items():
                if hmac.compare_digest(supplied, known_token):
                    supervisor = self._workers.get(owner_key)
                    if supervisor is not None:
                        return owner_key, supervisor
        return None

    async def start_for_user(self, owner_id: str) -> bool:
        """Start only the worker belonging to this authenticated account."""
        return await self.get_or_create(owner_id).start()

    async def stop_for_user(self, owner_id: str) -> bool:
        """Stop and release one account's worker resources."""
        owner_key = self._owner_key(owner_id)
        with self._lock:
            supervisor = self._workers.pop(owner_key, None)
            if supervisor is None:
                return False
            token = supervisor.worker.config.verify_token
            self._verify_token_owners.pop(token, None)
            self._allocated_ports.discard(supervisor.worker.config.port)
        await supervisor.stop()
        return True

    async def stop_all(self) -> None:
        """Stop all managed workers during application shutdown."""
        with self._lock:
            supervisors = list(self._workers.values())
            self._workers.clear()
            self._verify_token_owners.clear()
            self._allocated_ports.clear()
        for supervisor in supervisors:
            await supervisor.stop()

    def status_for_user(self, owner_id: str) -> dict:
        """Return only the requesting account's worker status."""
        owner_key = self._owner_key(owner_id)
        with self._lock:
            supervisor = self._workers.get(owner_key)
            return supervisor.status if supervisor else {"running": False, "worker": {"running": False}}

    def account_count(self) -> int:
        """Return the number of registered worker supervisors."""
        with self._lock:
            return len(self._workers)


# Global supervisor instance
_global_supervisor: Optional[WorkerSupervisor] = None
_supervisor_lock = threading.Lock()


def get_supervisor(settings: WhatsAppSettings) -> WorkerSupervisor:
    """Get or create the global WorkerSupervisor instance."""
    global _global_supervisor
    with _supervisor_lock:
        if _global_supervisor is None:
            _global_supervisor = WorkerSupervisor(settings)
        return _global_supervisor


def reset_supervisor() -> None:
    """Reset the global WorkerSupervisor (for testing)."""
    global _global_supervisor
    with _supervisor_lock:
        _global_supervisor = None