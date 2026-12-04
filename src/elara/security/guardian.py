"""
SecurityGuardian Daemon - Independent Security Enforcement Process.

Runs as a separate OS process with a Unix domain socket (Linux) / named pipe
(Windows) for IPC. The daemon is the single source of truth for security
decisions: no ELARA core component performs approval checks; all must go
through the daemon.

Architecture:
- Daemon process: forks from the client, runs a TCP-like loop on the socket
- Client process: connects to the socket, sends requests, receives responses
- Auth: per-connection HMAC-SHA256 challenge + daemon token (environment var)
- Protocol: length-prefixed JSON-RPC 2.0

Security invariants (fail-closed):
- Daemon crash, IPC timeout, parse failure, auth failure → DENIED
- No daemon → all tool execution fails (process cannot start)
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import math

logger = logging.getLogger(__name__)
import os
import secrets
import socket
import stat
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

class GuardianConfig:
    """Per-instance daemon configuration."""

    def __init__(
        self,
        socket_path: Optional[Path] = None,
        token: Optional[str] = None,
        max_pending: int = 16,
        connect_timeout: float = 10.0,
        request_timeout: float = 30.0,
        daemon_name: str = "security-guardian",
        token_file: Optional[Path] = None,
    ):
        if socket_path is None:
            raw_path = os.environ.get("ELARA_SECURITY_SOCKET", "~/.elara/run/security-guardian.sock")
            # Handle "~" prefix: replace with home directory
            if raw_path.startswith("~"):
                # After "~" might be "/" (e.g. "~/.elara/...")
                rest = raw_path[1:]  # Remove "~"
                if rest.startswith("/"):
                    rest = rest[1:]  # Remove "/" after "~"
                socket_path = Path.home() / rest
            else:
                socket_path = Path(raw_path)
        else:
            socket_path = Path(socket_path)
        self.socket_path = socket_path
        self.token_file = Path(token_file) if token_file else Path(
            os.environ.get(
                "ELARA_GUARDIAN_TOKEN_FILE",
                str(self.socket_path.with_suffix(".token")),
            )
        ).expanduser()
        configured_token = token or os.environ.get("ELARA_GUARDIAN_TOKEN")
        self.token = configured_token if configured_token else self._load_or_create_token()
        self.max_pending = max_pending
        self.connect_timeout = connect_timeout
        self.request_timeout = request_timeout
        self.daemon_name = daemon_name

    def _load_or_create_token(self) -> str:
        """Load a persistent per-user daemon token, creating it securely once."""
        self.token_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(self.token_file, flags)
        except FileNotFoundError:
            token = secrets.token_hex(32)
            create_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            try:
                fd = os.open(self.token_file, create_flags, 0o600)
            except FileExistsError:
                fd = os.open(self.token_file, flags)
            else:
                with os.fdopen(fd, "w", encoding="ascii") as stream:
                    stream.write(token + "\n")
                fd = os.open(self.token_file, flags)

        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            os.close(fd)
            raise RuntimeError("Guardian token path must be a regular file")
        if hasattr(os, "getuid") and info.st_uid != os.getuid():
            os.close(fd)
            raise RuntimeError("Guardian token file is not owned by the current user")
        if stat.S_IMODE(info.st_mode) & 0o077:
            os.close(fd)
            raise RuntimeError("Guardian token file permissions must be 0600")
        with os.fdopen(fd, "r", encoding="ascii") as stream:
            value = stream.read(256).strip()
        if len(value) != 64:
            raise RuntimeError("Guardian token file must contain a 64-character hex token")
        try:
            bytes.fromhex(value)
        except ValueError as exc:
            raise RuntimeError("Guardian token file contains invalid hex") from exc
        return value

    def socket_file(self) -> Path:
        """Resolve the socket file (creating parent dirs)."""
        self.socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        return self.socket_path


# ---------------------------------------------------------------------------
# IPC Model
# ---------------------------------------------------------------------------

@dataclass
class GuardianRequest:
    """A single IPC request from client → daemon."""
    request_id: str
    method: str                 # RPC method name
    params: dict[str, Any] = field(default_factory=dict)
    session_id: str = ""
    user_id: str = ""
    agent_identity: str = ""
    client_address: str = ""    # Unix socket peer address


@dataclass
class GuardianResponse:
    """A single IPC response from daemon → client."""
    request_id: str
    result: Optional[dict[str, Any]] = None
    error: Optional[dict[str, Any]] = None


@dataclass
class GuardianNotification:
    """One-way notification (no response expected)."""
    request_id: str
    event: str
    data: Optional[dict[str, Any]] = None


# ---------------------------------------------------------------------------
# IPC Protocol (JSON-RPC 2.0 style, length-prefixed)
# ---------------------------------------------------------------------------

class GuardianIPC:
    """
    Bidirectional IPC over a Unix domain socket.

    Framing: 4-byte little-endian message length + JSON payload.
    Client → Daemon: {"jsonrpc": "2.0", "id": "<uuid>", "method": "...", "params": {...}}
    Daemon → Client: {"jsonrpc": "2.0", "id": "<uuid>", "result": {...}|"error": {...}}
    """

    def __init__(self, config: GuardianConfig):
        self.config = config
        self.socket_file = config.socket_file()
        self._server: Optional[asyncio.AbstractServer] = None
        self._running = False
        self._owns_socket = False
        self._lock = threading.Lock()

    def _generate_key(self, peer: str = "") -> bytes:
        """Generate the HMAC key from the daemon token + peer address."""
        # Concatenate: token (32 bytes) + peer address (hex) + constant salt
        salt = b"elara-guardian-2026"
        peer_hex = peer.encode().hex() if peer else ""
        to_sign = self.config.token.encode() + salt + peer_hex.encode()
        return hmac.new(salt, to_sign, hashlib.sha256).digest()

    def _make_challenge(self, peer: str = "") -> tuple[bytes, bytes]:
        """Create HMAC-SHA256 challenge: nonce and precomputed HMAC of nonce."""
        nonce = secrets.token_bytes(32)
        key = self._generate_key(peer)
        expected = hmac.new(key, nonce, hashlib.sha256).digest()
        return nonce, expected

    def _verify_challenge(self, nonce: bytes, response: bytes, peer: str) -> bool:
        """Verify client response matches expected HMAC."""
        key = self._generate_key(peer)
        expected = hmac.new(key, nonce, hashlib.sha256).digest()
        # Constant-time comparison to prevent timing attacks
        return hmac.compare_digest(response, expected)

    def _serialize(self, obj: Any) -> bytes:
        return json.dumps(obj, default=str).encode("utf-8")

    def _deserialize(self, data: bytes) -> Any:
        return json.loads(data.decode("utf-8"))

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        """Handle a single client connection."""
        client_addr = writer.get_extra_info("peername")
        response: Optional[dict[str, Any]] = None
        try:
            # Step 1: Challenge-response auth
            nonce, expected = self._make_challenge("")
            writer.write(len(nonce).to_bytes(4, "little"))
            writer.write(nonce)
            await writer.drain()

            # Read response
            raw_len = await reader.readexactly(4)
            resp_len = int.from_bytes(raw_len, "little")
            resp_data = await reader.readexactly(resp_len)
            resp = self._deserialize(resp_data)
            client_nonce = resp.get("nonce", "")
            client_response = resp.get("hmac", "")
            try:
                client_nonce_bytes = bytes.fromhex(client_nonce)
                client_response_bytes = bytes.fromhex(client_response)
            except (TypeError, ValueError):
                client_nonce_bytes = b""
                client_response_bytes = b""

            if (
                not hmac.compare_digest(client_nonce_bytes, nonce)
                or not self._verify_challenge(client_nonce_bytes, client_response_bytes, "")
            ):
                writer.close()
                await writer.wait_closed()
                return

            # Step 2: Process requests
            while self._running:
                # Read length
                try:
                    raw_len = await reader.readexactly(4)
                except asyncio.IncompleteReadError:
                    break
                if not raw_len:
                    break
                msg_len = int.from_bytes(raw_len, "little")
                if msg_len == 0 or msg_len > 1024 * 1024:  # 1MB max message
                    break
                try:
                    msg_data = await reader.readexactly(msg_len)
                except asyncio.IncompleteReadError:
                    break

                try:
                    msg = self._deserialize(msg_data)
                except json.JSONDecodeError:
                    # Fail-closed: invalid JSON → error response
                    error_response = {
                        "jsonrpc": "2.0",
                        "id": "",
                        "error": {"code": -32700, "message": "Parse error"},
                    }
                    payload = self._serialize(error_response)
                    writer.write(len(payload).to_bytes(4, "little"))
                    writer.write(payload)
                    await writer.drain()
                    continue

                request_id = msg.get("id", str(uuid.uuid4()))
                method = msg.get("method", "")
                params = msg.get("params", {})

                # Dispatch to handler
                handler = getattr(self, f"_handle_{method}", None)
                if handler is None:
                    error_response = {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": -32601, "message": f"Method not found: {method}"},
                    }
                    payload = self._serialize(error_response)
                    writer.write(len(payload).to_bytes(4, "little"))
                    writer.write(payload)
                    await writer.drain()
                    continue

                try:
                    result = await handler(request_id, params, self)
                    response = {"jsonrpc": "2.0", "id": request_id, "result": result}
                except Exception as e:
                    response = {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": -32603, "message": str(e)},
                    }

                payload = self._serialize(response)
                writer.write(len(payload).to_bytes(4, "little"))
                writer.write(payload)
                await writer.drain()

        except (ConnectionResetError, asyncio.CancelledError):
            pass
        except Exception as e:
            # Fail-closed: always send a structured JSON-RPC error so the
            # client never blocks waiting for a response on an
            # authorization-critical connection. Log the exception before
            # denying.
            self._log_guardian_error(
                "client_error", {"error": f"{type(e).__name__}: {e}"}
            )
            await self._send_jsonrpc_error(writer, "", -32603, "Internal error")
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def start(self):
        """Start the daemon server."""
        if self.socket_file.exists():
            if not self.socket_file.is_socket():
                raise RuntimeError(
                    f"Refusing to replace non-socket Guardian path: {self.socket_file}"
                )
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.settimeout(0.25)
                probe.connect(str(self.socket_file))
            except (ConnectionRefusedError, FileNotFoundError):
                self.socket_file.unlink()  # Remove a stale socket only.
            else:
                raise RuntimeError(
                    f"Security Guardian is already listening at {self.socket_file}"
                )
            finally:
                probe.close()
        self._running = True
        self._server = await asyncio.start_unix_server(
            self._handle_client, path=str(self.socket_file), backlog=64
        )
        # The socket may expose privileged approval and audit operations.
        # Restrict it to the current OS user even when the process umask is permissive.
        self.socket_file.chmod(0o600)
        self._owns_socket = True

    async def stop(self):
        """Stop the daemon server."""
        self._running = False
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        if self._owns_socket:
            try:
                if self.socket_file.is_socket():
                    self.socket_file.unlink()
            except FileNotFoundError:
                pass
            finally:
                self._owns_socket = False

    async def _send_jsonrpc_error(
        self, writer: asyncio.StreamWriter, request_id: str, code: int, message: str
    ) -> None:
        """Send a JSON-RPC 2.0 error response; best-effort, never raises."""
        error_response = {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": message},
        }
        try:
            payload = self._serialize(error_response)
            writer.write(len(payload).to_bytes(4, "little"))
            writer.write(payload)
            # Best-effort flush: the connection may already be half-closed.
            try:
                await writer.drain()
            except Exception:
                pass
        except Exception:
            pass

    def _log_guardian_error(self, event_type: str, details: dict[str, Any]) -> None:
        """Log guardian-level errors to the audit trail (fail-closed)."""
        try:
            logger.warning(
                "guardian_error event=%s detail=%s",
                event_type,
                json.dumps(details, default=str),
            )
        except Exception:
            pass

    async def call(self, method: str, params: dict[str, Any] = None) -> dict[str, Any]:
        """Make a synchronous call to the daemon (for testing/sync clients)."""
        if params is None:
            params = {}
        request_id = str(uuid.uuid4())
        payload = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
            "params": params,
        }
        payload_bytes = self._serialize(payload)

        # Connect to daemon
        if not self.socket_file.exists():
            return {"error": f"Daemon socket not found: {self.socket_file}"}

        reader, writer = await asyncio.open_unix_connection(str(self.socket_file))

        # Authenticate to the daemon using its fresh nonce.
        raw_len = await asyncio.wait_for(reader.readexactly(4), self.config.connect_timeout)
        nonce_len = int.from_bytes(raw_len, "little")
        if nonce_len != 32:
            writer.close()
            await writer.wait_closed()
            return {"error": "Invalid authentication challenge"}
        nonce = await asyncio.wait_for(reader.readexactly(nonce_len), self.config.connect_timeout)
        key = self._generate_key("")
        response = hmac.new(key, nonce, hashlib.sha256).digest()
        challenge_response = self._serialize({"nonce": nonce.hex(), "hmac": response.hex()})
        writer.write(len(challenge_response).to_bytes(4, "little"))
        writer.write(challenge_response)
        await writer.drain()

        # Send request
        writer.write(len(payload_bytes).to_bytes(4, "little"))
        writer.write(payload_bytes)
        await writer.drain()

        # Read response
        raw_len = await reader.readexactly(4)
        resp_len = int.from_bytes(raw_len, "little")
        resp_data = await reader.readexactly(resp_len)
        resp = self._deserialize(resp_data)

        writer.close()
        await writer.wait_closed()

        if "error" in resp:
            return {"error": resp["error"]}
        return resp.get("result", {})


# ---------------------------------------------------------------------------
# RPC Handlers (called by the IPC loop)
# ---------------------------------------------------------------------------

class SecurityGuardian(GuardianIPC):
    """
    The actual security enforcement daemon.

    RPC methods:
    - check_approval: Check if an action is approved
    - provide_approval: Provide an explicit approval decision
    - get_decision: Get the decision for a specific action
    - health: Health check
    - rotate_key: Rotate the encryption key
    - attestation_register: Register security attestation
    - audit_sign: Sign audit event (for tamper-proof chain)
    """

    def __init__(self, config: GuardianConfig):
        super().__init__(config)
        self._lock = threading.RLock()
        self._approvals: dict[str, dict[str, Any]] = {}
        self._attestations: dict[str, dict[str, Any]] = {}
        self._key_ring: dict[str, bytes] = {}  # key_id → key

    async def _handle_check_approval(self, request_id: str, params: dict[str, Any], ipc: GuardianIPC) -> dict[str, Any]:
        """Check if an action is approved by the security daemon."""
        action_id = params.get("action_id", "")
        command = params.get("command", "")
        session_id = params.get("session_id", "")
        user_id = params.get("user_id", "")
        binding_digest = params.get("binding_digest", "")
        deadline = params.get("deadline", 0)

        if not action_id or not command or not session_id or not user_id:
            return {"approved": False, "reason": "Missing action, command, session, or user"}

        # Check if this action has an explicit override
        with self._lock:
            approval = self._approvals.get(action_id)
            if approval is None:
                return {"approved": False, "reason": "No approval found for action"}

            # Bind approval to the exact command and caller context.
            if not hmac.compare_digest(str(approval.get("command", "")), str(command)):
                return {"approved": False, "reason": "Command mismatch"}
            if approval.get("session_id") != session_id:
                return {"approved": False, "reason": "Session mismatch"}
            if approval.get("user_id") != user_id:
                return {"approved": False, "reason": "User mismatch"}

            # The human approval must be bound to the full canonical action,
            # not merely a display command or a truncated target string.
            stored_binding = approval.get("binding_digest", "")
            if (
                not isinstance(binding_digest, str)
                or len(binding_digest) != 64
                or not isinstance(stored_binding, str)
                or len(stored_binding) != 64
            ):
                return {"approved": False, "reason": "Action binding digest is required"}
            try:
                bytes.fromhex(binding_digest)
                bytes.fromhex(stored_binding)
            except ValueError:
                return {"approved": False, "reason": "Invalid action binding digest"}
            if not hmac.compare_digest(stored_binding, binding_digest):
                return {"approved": False, "reason": "Action binding mismatch"}

            now = datetime.now(timezone.utc)
            expires_at = approval.get("expires_at")
            # Approval records without an explicit, timezone-aware expiry are
            # never valid. Also cap the lifetime so a malformed/internal record
            # cannot accidentally create a long-lived authorization.
            if not isinstance(expires_at, str) or not expires_at:
                return {"approved": False, "reason": "Approval expiry is required"}
            try:
                expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                if expiry.tzinfo is None or expiry.utcoffset() is None:
                    return {"approved": False, "reason": "Approval expiry must include a timezone"}
                remaining = (expiry - now).total_seconds()
                if remaining <= 0:
                    return {"approved": False, "reason": "Approval expired or invalid"}
                if remaining > 300:
                    return {"approved": False, "reason": "Approval expiry exceeds the 5-minute limit"}
            except (TypeError, ValueError, OverflowError):
                return {"approved": False, "reason": "Invalid approval expiry"}
            if deadline is not None:
                try:
                    numeric_deadline = float(deadline)
                    if not math.isfinite(numeric_deadline):
                        raise ValueError("deadline must be finite")
                    if now.timestamp() >= numeric_deadline:
                        return {"approved": False, "reason": "Request deadline expired"}
                except (TypeError, ValueError, OverflowError):
                    return {"approved": False, "reason": "Invalid request deadline"}
            if approval.get("approved") is not True:
                self._approvals.pop(action_id, None)
                return {"approved": False, "reason": "Approval denied"}

            # Consume atomically: an approval authorizes exactly one check.
            # Remove it before returning success so concurrent/replayed calls
            # cannot reuse the same action_id.
            consumed = self._approvals.pop(action_id)
            return {
                "approved": True,
                "command": consumed.get("command", ""),
                "approved_by": consumed.get("approved_by", ""),
                "approved_at": consumed.get("approved_at", ""),
                "expires_at": consumed.get("expires_at", ""),
                "consumed": True,
            }

    async def _handle_provide_approval(self, request_id: str, params: dict[str, Any], ipc: GuardianIPC) -> dict[str, Any]:
        """Reject approval creation over the shared client-authenticated IPC channel.

        The daemon's ordinary HMAC token authenticates ELARA clients; it does
        not prove that a human explicitly approved a sensitive action. Until
        a separately authenticated interactive approval channel exists, this
        RPC must remain disabled rather than letting any client mint approvals.
        """
        raise PermissionError(
            "Approval creation is disabled on the shared client IPC channel; "
            "a trusted interactive approval channel is not configured"
        )

    async def _handle_get_decision(self, request_id: str, params: dict[str, Any], ipc: GuardianIPC) -> dict[str, Any]:
        """Get the recorded decision for an action."""
        action_id = params.get("action_id", "")
        session_id = params.get("session_id", "")
        user_id = params.get("user_id", "")
        with self._lock:
            approval = self._approvals.get(action_id)
            if approval is None:
                return {"approved": False, "reason": "No decision recorded"}
            # Validate session and user binding (fail-closed)
            if approval.get("session_id") != session_id:
                return {"approved": False, "reason": "Session mismatch"}
            if approval.get("user_id") != user_id:
                return {"approved": False, "reason": "User mismatch"}
            return approval

    async def _handle_health(self, request_id: str, params: dict[str, Any], ipc: GuardianIPC) -> dict[str, Any]:
        """Health check."""
        return {
            "status": "ok",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "version": "1.0.0",
            "approvals_count": len(self._approvals),
            "socket": str(self.config.socket_file),
        }

    async def _handle_rotate_key(self, request_id: str, params: dict[str, Any], ipc: GuardianIPC) -> dict[str, Any]:
        """Rotate the encryption key after strict key material validation."""
        new_master_key = params.get("new_master_key")
        if not isinstance(new_master_key, str):
            raise ValueError("new_master_key must be a 64-character hexadecimal string")
        if len(new_master_key) != 64:
            raise ValueError("new_master_key must be a 64-character hexadecimal string")
        try:
            key_material = bytes.fromhex(new_master_key)
        except ValueError as exc:
            raise ValueError("Master key must contain only hexadecimal characters") from exc
        if len(key_material) != 32:
            raise ValueError("Master key must encode exactly 32 bytes")

        key_id = f"key:{uuid.uuid4().hex}"
        with self._lock:
            self._key_ring[key_id] = key_material
        return {"key_id": key_id, "rotated": True}

    async def _handle_attestation_register(self, request_id: str, params: dict[str, Any], ipc: GuardianIPC) -> dict[str, Any]:
        """Register a bounded, immutable security attestation record."""
        attestation_id = params.get("id") or f"attestation:{uuid.uuid4().hex}"
        attestation_type = params.get("type", "security_baseline")
        data = params.get("data", {})
        signer = params.get("signer", "guardian")

        if not isinstance(attestation_id, str) or not attestation_id.strip() or len(attestation_id) > 128:
            raise ValueError("Attestation id must be a non-empty string of at most 128 characters")
        if not isinstance(attestation_type, str) or not attestation_type.strip() or len(attestation_type) > 64:
            raise ValueError("Attestation type must be a non-empty string of at most 64 characters")
        if not isinstance(data, dict):
            raise ValueError("Attestation data must be a JSON object")
        if not isinstance(signer, str) or not signer.strip() or len(signer) > 128:
            raise ValueError("Attestation signer must be a non-empty string of at most 128 characters")
        try:
            encoded_data = json.dumps(data, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ValueError("Attestation data must contain valid JSON values") from exc
        if len(encoded_data) > 65536:
            raise ValueError("Attestation data exceeds the 64 KiB limit")

        attestation = {
            "id": attestation_id,
            "type": attestation_type,
            "data": data,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "signer": signer,
        }
        with self._lock:
            if attestation_id in self._attestations:
                raise ValueError("Attestation id already exists")
            self._attestations[attestation_id] = attestation
        return attestation

    async def _handle_audit_sign(self, request_id: str, params: dict[str, Any], ipc: GuardianIPC) -> dict[str, Any]:
        """Sign an audit event hash for tamper-proof chain."""
        event_hash = params.get("event_hash", "")
        signer = params.get("signer", self.config.token[:16])

        # HMAC-SHA256 sign the event hash with the daemon secret
        signature = hmac.new(
            self.config.token.encode(),
            event_hash.encode(),
            hashlib.sha256,
        ).hexdigest()

        return {
            "event_hash": event_hash,
            "signature": signature[:64],
            "signer": signer,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
