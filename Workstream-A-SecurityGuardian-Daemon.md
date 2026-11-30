# Workstream A: SecurityGuardian/SecurityEngine Daemon with IPC

## Workstream A: SecurityGuardian/SecurityEngine Daemon with IPC

This workstream implements SecurityEngine as an independent enforcement daemon process, communicating with ELARA core via IPC (Unix domain socket on Linux, named pipe on Windows). The daemon provides mandatory approval verification, credential vault access, sandbox orchestration, and audit logging — all of which cannot be bypassed by ELARA core, agents, or subordinate components.

---

### Daemon Architecture

The SecurityEngine daemon runs as a separate OS process (systemd service on Linux, Windows Service on Windows). ELARA core communicates with the daemon exclusively via IPC; direct ToolExecutor instantiation is impossible from within ELARA — `import ToolExecutor` raises `ImportError`.

**Process isolation:**

- SecurityEngine daemon process with its own Python interpreter instance
- Listens on `/var/run/elara/security-engine.sock` (Linux) or `\\.\pipe\elara-security-engine` (Windows)
- File permissions: socket owned by `elara:elara` group, `0o660`; pipe ACLs restricted to `elara` service account
- Master key never loaded into ELARA core process memory — retrieved from daemon via authenticated IPC call
- On daemon crash or termination: all tool execution blocked (fail-closed); ELARA core enters degraded mode with audit log entry

**IPC connection lifecycle:**

1. ELARA core establishes connection to daemon socket/pipe
2. Daemon performs HMAC-SHA256 auth challenge (see Auth Mechanism)
3. Upon successful auth, daemon grants session with verified capabilities
4. All subsequent RPC calls authenticated against session
5. Session expires after 30 minutes of inactivity or daemon restart
6. Graceful shutdown: daemon flushes pending operations, persists approval state, then exits

**RPC method table (JSON-RPC 2.0 over length-prefixed transport):**

| Method | Parameters | Returns | Fail-closed |
|--------|-----------|---------|-------------|
| `verify_approval` | `{approval_id, session_id, user_id, decision}` | `{approved: bool, consumed: bool}` | `decision != "YES" or invalid signature -> {approved: false}` |
| `get_credential` | `{site, username, session_id}` | `{password: str} or {error: str}` | Missing fields -> `{error: "unauthorized"}` |
| `store_credential` | `{site, username, password, metadata, session_id}` | `{stored: bool}` | Invalid format -> `{stored: false}` |
| `list_credentials` | `{session_id}` | `{credentials: list}` | Missing auth -> `{error: "unauthorized"}` |
| `encrypt_data` | `{data, aad, session_id}` | `{blob: bytes (base64)}` | Invalid input -> `{error: "invalid_input"}` |
| `decrypt_data` | `{blob (base64), aad, session_id}` | `{plaintext: str}` | Invalid blob -> `{error: "decryption_failed"}` |
| `get_stats` | `{session_id}` | `{keyring_backend, master_key_fingerprint}` | Missing auth -> `{error: "unauthorized"}` |
| `exit` | `{}` | `{}` | Clean shutdown |

**Failure semantics:** Any missing parameter, invalid JSON, authentication failure, or daemon internal error on any RPC method returns a DENIED response rather than exposing internal details or allowing execution to proceed.

---

### IPC Protocol: Length-Prefixed JSON RPC

**Transport:**

- **Linux:** Unix domain socket (`AF_UNIX`, `SOCK_STREAM`)
- **Windows:** Named pipe (`\\.\pipe\elara-security-engine`)
- Byte order: Little-endian (x86 / AMD64)

**Framing format (each RPC message):**

```
+----+---------------------+----------------------+
| Len (4 bytes, uint32) | JSON-RPC payload (Len bytes) |
+----+---------------------+----------------------+
```

- `Len` includes the entire JSON payload length (not including the 4-byte length prefix)
- JSON-RPC 2.0 payload: `{"jsonrpc": "2.0", "method": "...", "params": {...}, "id": ...}` or response
- Endianness: little-endian uint32 for `Len`
- Connection persists for session duration; messages framed strictly by length
- Read exact number of bytes before parsing JSON; partial reads retried until full message received or connection closed

**Error handling in protocol:**

- Malformed length prefix (not a valid uint32, or 0, or > 1MB) -> close connection, audit `ipc_malformed_length`
- JSON parse error -> close connection, audit `ipc_json_parse_error`
- JSON-RPC error object returned as: `{"jsonrpc": "2.0", "error": {"code": N, "message": "..."}, "id": ...}`
- Connection terminated on any protocol violation; ELARA core treats daemon disconnection as fail-closed

---

### Auth Mechanism: HMAC-SHA256 Challenge + Daemon Token

**Handshake sequence (executed on every new IPC connection):**

1. **Client → Daemon:** `{ "type": "hello", "client_id": "<random UUID4>" }`
2. **Daemon → Client:** `{ "challenge": "<base64-encoded 32-byte nonce>" }`
3. **Client → Daemon:** `{ "response": "<base64-encoded HMAC-SHA256(challenge, master_key)>" }`
   - The `master_key` is the ELARA core's OS keyring-stored master key (32 bytes)
   - HMAC-SHA256 computed as: `hmac.new(master_key, challenge_bytes, hashlib.sha256).digest()`
4. **Daemon → Client:** `{ "status": "approved", "daemon_token": "<base64-encoded 32-byte session key>" }`
   - If response verified: daemon derives session key via HKDF (see below)
   - If response invalid: daemon closes connection, audit `auth_failed`

**Daemon token:** The 32-byte session key is the HKDF-derived key for the duration of the IPC session. Included in every subsequent RPC call's `params` as `session_key` (base64). Omission or invalid session key -> `{error: "unauthorized"}` on all methods.

**Key hierarchy:**

```
Master Key (32 bytes, from OS keyring)
    |
    +-- HKDF-SHA256 -> Session Key (32 bytes, per-IPC-connection)
              salt = challenge nonce (32 bytes)
              info = b"elara-daemon-session"
```

---

### HKDF Session Key Derivation

Uses the existing `CryptoEngine._derive_dek` pattern from `blob.py`, adapted for session key derivation:

```python
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

def derive_session_key(master_key: bytes, challenge_nonce: bytes) -> bytes:
    """Derive a per-connection session key using HKDF-SHA256."""
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=challenge_nonce,  # 32-byte nonce from auth challenge
        info=b"elara-daemon-session",
    )
    return hkdf.derive(master_key)
```

**Usage:** The derived session key is used for:
- Authenticating all subsequent RPC calls (session_key parameter)
- HMAC verification of outgoing/ incoming messages (optional add-on)
- Key rotation: new challenge derived on reconnection

**Verified:** This reuses the same HKDF infrastructure from `blob.py` (AES-256-GCM key derivation), ensuring consistency with the existing encryption-at-rest layer.

---

### Fail-Closed Enforcement (All Failures → DENIED)

The SecurityEngine daemon enforces fail-closed semantics across all failure modes. There is **no** fail-open path. Every failure category results in DENIED:

| Failure Category | Behavior |
|-----------------|----------|
| IPC connection refused / daemon not running | ELARA core cannot execute any tool that requires daemon verification; tool execution blocked, audit logged |
| Auth challenge response invalid | Connection closed, `{approved: false}` returned, all subsequent calls `{error: "unauthorized"}` |
| Session key missing or invalid | All RPC methods return `{error: "unauthorized"}` |
| RPC method not found / invalid JSON-RPC | `{error: "method_not_found"}` — treated as DENIED for tool execution |
| Protocol violation (bad length prefix, JSON parse error) | Connection terminated, ELARA core enters fail-closed mode |
| Daemon process crashed mid-operation | All in-progress operations halted; ELARA core cannot resume until daemon restarted |
| Rate limit exceeded on daemon | Requests rejected until cooldown period elapses |
| Timeout waiting for daemon response ( > 30s ) | Request treated as DENIED, audit logged as `daemon_timeout` |
| Any exception in daemon handler | Caught, `{error: "internal_error"}` returned, execution blocked |

**Design principle:** The daemon is the sole authority for approval verification, credential access, and sandbox orchestration. ELARA core never has a local bypass. Even if ELARA core's internal ToolSafetyPolicy says "approved", the daemon's decision is authoritative. If the daemon is unreachable or returns any non-approved response, tool execution is blocked.

---

### Existing Components Reused

The following existing SecurityEngine modules are reused (some adapted, some used as-is) for the daemon implementation:

| Component | Current Path | Reuse Pattern |
|-----------|-------------|---------------|
| `__init__.py` | `src/elara/security/__init__.py` | Exports `SecurityEngine` class; daemon inherits from same base but runs as separate process |
| `blob.py` | `src/elara/security/blob.py` | `CryptoEngine`, `BlobFormat`, `EncryptedBlob` — reused for credential encryption and HKDF session key derivation |
| `keyring.py` | `src/elara/security/keyring.py` | `KeyringManager` — master key retrieval from OS keyring (Linux: libsecret/gnome-keyring/kwallet, Windows: Credential Manager, macOS: Keychain) |
| `vault.py` | `src/elara/security/vault.py` | `CredentialVault` — encrypted credential storage with AES-256-GCM; daemon's vault operations use this layer |
| `migration.py` | `src/elara/security/migration.py` | `MigrationEngine` — legacy Fernet→AES-GCM migration; daemon may trigger auto-migration on first run |
| `audit.py` | `src/elara/security/audit.py` | `AuditLogger` — structured JSON audit logging; daemon writes all auth events, approval decisions, credential accesses to audit log |

**Adaptations for daemon mode:**

- `CryptoEngine` methods (`encrypt`, `decrypt`) called from daemon process instead of from ELARA core
- `KeyringManager.ensure_master_key()` invoked by daemon (not by ELARA core process)
- `CredentialVault` operations (`store_credential`, `retrieve_credential`, etc.) gated behind daemon RPC calls
- `AuditLogger.log()` called from daemon with event type + details (no sensitive data in details)
- `MigrationEngine.migrate()` triggered on daemon first startup if legacy vault detected

---

### Missing Components (to be implemented for daemon)

The following components need to be built/new for the SecurityEngine daemon:

| Component | Purpose |
|-----------|---------|
| `daemon_main.py` | Entry point for SecurityEngine daemon process; socket/pipe listener, RPC handler, auth handshake |
| `daemon_rpc.py` | JSON-RPC 2.0 method implementations (`verify_approval`, `get_credential`, etc.) |
| `daemon_auth.py` | HMAC-SHA256 auth challenge + session key derivation (HKDF) |
| `daemon_ipc.py` | Length-prefixed transport over Unix socket (Linux) / named pipe (Windows) |
| `daemon_state.py` | Persistent approval state in encrypted SQLite; consumed approval IDs; session management |
| `daemon_sandbox.py` | Sandbox orchestration: Windows Job Object setup / Docker container spawn for tool execution |
| `daemon_acl.py` | Role-based access control (READER/EDITOR/ADMIN) enforced by daemon on every RPC call |
| `daemon_signal.py` | SIGTERM/SIGINT handler: flush checkpoints, persist approval state, graceful exit |
| `elara/daemon_client.py` | ELARA core client library: connect, auth handshake, RPC call helpers, session management |
| `security_guardian_enforcer.py` | High-level enforcer that ELARA core imports (thin wrapper that routes all through daemon IPC) |

**Note:** The core crypto, keyring, vault, and audit layers already exist and are reused. The new work is primarily the daemon process, IPC protocol, auth handshake, and fail-closed enforcement architecture.

---

### Acceptance Criteria

**Workstream A is complete when all of the following are verified:**

- [ ] SecurityEngine daemon runs as a separate OS process (Linux systemd service / Windows Service)
- [ ] Daemon listens on Unix domain socket (`/var/run/elara/security-engine.sock`) with `0o660` permissions or named pipe (`\\.\pipe\elara-security-engine`) with restricted ACLs
- [ ] IPC protocol: length-prefixed JSON-RPC 2.0 messages (4-byte uint32 little-endian length prefix)
- [ ] Auth handshake: HMAC-SHA256 challenge-response with daemon-stored master key; invalid response -> connection closed
- [ ] HKDF-SHA256 session key derivation from master key + challenge nonce; session key included in every RPC call
- [ ] All RPC methods (`verify_approval`, `get_credential`, `store_credential`, `list_credentials`, `encrypt_data`, `decrypt_data`, `get_stats`) return `{error: "unauthorized"}` when session key missing/invalid
- [ ] Fail-closed enforcement: every failure mode (IPC error, auth failure, protocol violation, daemon timeout, exception) results in DENIED — execution blocked, audit logged
- [ ] Daemon crash / termination: all tool execution fails; ELARA core enters degraded mode with audit log entry
- [ ] Existing components reused: `blob.py`, `keyring.py`, `vault.py`, `migration.py`, `audit.py`, `__init__.py` all integrated via daemon IPC
- [ ] ELARA core cannot execute tools without daemon verification — `ToolExecutor` imports raise `ImportError` from within ELARA process
- [ ] Session management: 30-minute inactivity timeout; daemon restart invalidates all sessions; reconnection requires new auth handshake
- [ ] Audit logging: every auth attempt, approval decision, credential access, sandbox violation logged as JSON line to daemon's audit log with rotation (10MB, 5 backups)
- [ ] Verified: kill daemon process -> all tool execution in ELARA core fails immediately with `{error: "daemon_unavailable"}`