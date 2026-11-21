# ELARA — Security Architecture & Limitations

**Effective Date:** 2026-11-21  
**Version:** 1.0.0  
**Project:** ELARA AI Assistant (Self-Hosted)

---

## 1. Security Posture Summary

ELARA v0.1.0 is a **self-hosted AI assistant with foundational security controls and significant gaps**. It implements deterministic approval, three-tier tool safety, and WAL-mode SQLite persistence, but **lacks encryption at rest, sandboxing, audit persistence, and rate limiting**.

| Security Domain | Status | Priority |
|-----------------|--------|----------|
| Deterministic approval | ✅ Implemented | Core |
| Three-tier tool safety | ✅ Implemented | Core |
| JWT authentication | ✅ Implemented | Core |
| API key auth | ✅ Implemented | Core |
| Role-based access | ⚠️ Advisory only | Medium |
| WAL-mode SQLite | ✅ Implemented | Core |
| Atomic task claiming | ✅ Implemented | Core |
| Structured audit log | ⚠️ In-memory only | High |
| Encryption at rest | ❌ Not implemented | High |
| Process sandboxing | ❌ Not implemented | High |
| OS keyring integration | ❌ Not implemented | High |
| Token rotation | ❌ Not implemented | Medium |
| Rate limiting | ❌ Not implemented | Medium |
| Graceful shutdown | ❌ Not implemented | High |
| Log rotation | ⚠️ Raw streams, no rotation | Low |
| Session binding | ❌ Not implemented | High |
| Approval escalation | ❌ Not implemented | Medium |
| Network hardening | ✅ localhost-only default | Core |

**Overall: v0.1.0 is suitable for single-user, local use with physical/logical access controls. Do not expose to untrusted networks without implementing all High-priority items.**

---

## 2. Network Exposure

### 2.1 Default Configuration

- **Bind address:** `127.0.0.1` (localhost) — configured via `ELARA_HOST` env var
- **Default port:** `8000` — configurable via `ELARA_PORT`
- **Onboarding wizard:** localhost-only (`/onboarding/*`)
- **CORS:** restricted to localhost origins by default (`ELARA_CORS_ORIGINS` env var)

### 2.2 Exposed Endpoints

| Endpoint | Auth | Exposure | Notes |
|----------|------|----------|-------|
| `GET /health` | Public | ✅ | Status check |
| `GET /status` | Public | ✅ | Provider connectivity |
| `POST /chat` | Required | ⚠️ | If bound to public IP, any caller can use |
| `WebSocket /ws/live` | None (Gemini key required) | ⚠️ | Gemini key exposure in client |
| `WebSocket /v1/live` | None | ⚠️ | Streaming logs + cell events |
| `/v1/*` | API key or JWT | ⚠️ | Protected by middleware |
| `/static/*` | API key or JWT | ⚠️ | Protected by middleware |
| `/onboarding/*` | Public (localhost only) | ⚠️ | QR code + setup |

### 2.3 Security Implications

**Binding to `0.0.0.0` (public) without additional controls is NOT recommended:**

1. **No rate limiting** — `/chat` and `/tasks` endpoints can be flooded
2. **No request metering** — no cost tracking, token counting, or quota enforcement
3. **No IP-based access control** — middleware accepts any credentials from any IP
4. **No DDoS protection** — stateless, no circuit breaker
5. **JWT 7-day expiry** — long-lived tokens increase blast radius if leaked
6. **WebSocket /v1/live streams audit logs** — may contain sensitive data (paths, tokens)
7. **No TLS termination** — HTTP only; external traffic is unencrypted

### 2.4 Recommended Hardening for Public Exposure

| Control | Implementation |
|---------|----------------|
| TLS termination | Reverse proxy (nginx/Traefik/Caddy) with auto-renewed certs |
| Rate limiting | `slowapi` middleware (60 req/min `/chat`, 10 req/min `/tasks`) |
| IP allow-list | Firewall rules + middleware IP allow-list |
| JWT rotation | Shorter TTL + rotation server |
| Audit logging | `AuditWriter` active; review logs regularly |
| Network isolation | Place behind VPN or internal network only |
| Credential vault | Use OS keyring (C1) instead of plaintext env vars |

---

## 3. Authentication Architecture

### 3.1 Components

```
┌────────────────────────────────────────────────────────────┐
│ FastAPI App (server.py)                                     │
│  ├─ api_key_middleware (X-API-Key vs ELARA_API_KEY)        │
│  ├─ JWT decode (jose.jwt.decode, HS256)                    │
│  ├─ Role-based permission (has_permission)                 │
│  └─ audit_middleware (request logging)                     │
├────────────────────────────────────────────────────────────┤
│ Auth Routes (/v1/auth/*)                                   │
│  ├─ register (email, password, role)                       │
│  ├─ login (email, password)                                │
│  ├─ change-password (migrated admin)                       │
│  ├─ me (get current user)                                  │
│  └─ logout (audit event)                                   │
├────────────────────────────────────────────────────────────┤
│ Storage                                                    │
│  ├─ In-memory user dict (`_users`)                         │
│  └─ JWT: {sub, role, iat, exp, sid} (7-day TTL)            │
└────────────────────────────────────────────────────────────┘
```

### 3.2 Current State

| Aspect | Status | Notes |
|--------|--------|-------|
| Password hashing | ✅ PBKDF2-SHA256, 100k iters | Stdlib only, no password in plain text |
| Password change | ✅ Migrated admin requires change | Enforced via `password_change_required` flag |
| Session management | ⚠️ JWT stateless | No session revocation, no concurrent logout |
| Token refresh | ❌ None | 7-day expiry requires re-login |
| Login rate limiting | ❌ None | Brute-force vulnerability on login endpoint |
| Account lockout | ❌ None | No throttle or lockout after failed attempts |
| Secret management | ✅ env var | `ELARA_JWT_SECRET` (dev fallback if unset) |

### 3.3 Limitations

1. **No brute-force protection** — unlimited login attempts
2. **No password complexity enforcement** — min 6 chars only (onboarding validator)
3. **No MFA** — single-factor authentication only
4. **No device tracking** — no session device binding
5. **JWT secret fallback** — dev fallback secret in `auth_routes.py:76` (S105)
6. **No certificate-based auth** — no mTLS or client certificates
7. **No OAuth** — no third-party identity federation (future)

---

## 4. Data Security

### 4.1 Encryption at Rest

**❌ NOT IMPLEMENTED** in v0.1.0.

| Store | Encryption | Implementation Status |
|-------|------------|----------------------|
| `memories.json` | ❌ Plain text | `SECURITY_RELIABILITY_SPEC.md` C2 |
| `tasks.db` | ❌ Plain text | SQLite WAL, no encryption |
| `checkpoints.db` | ❌ Plain text | SQLite WAL, no encryption |
| `bootstrap_state.json` | ❌ Plain text | JSON file |
| `onboarding_state.json` | ❌ Plain text (0600 perms) | File permissions only |
| `whatsapp/session.db` | ❌ Plain text | SQLite |

### 4.2 Encryption in Transit

| Connection | Protocol | Notes |
|------------|----------|-------|
| ELARA → Gemini | HTTPS | `google-genai` SDK, TLS by default |
| ELARA → Ollama | HTTP (localhost) | No TLS; `ELARA_OLLAMA_URL` |
| ELARA → Magnitude | HTTP (localhost) | No TLS; `ELARA_MAGNITUDE_URL` |
| ELARA → FreeLLM | HTTPS or HTTP | `ELARA_FREE_LLM_BASE_URL` |
| edge-tts (Microsoft) | HTTPS | TTS synthesis |
| WhatsApp (Meta) | HTTPS + LAN | QR pairing, local bridge |

### 4.3 Credential Handling

| Credential | Storage | Protection Level |
|------------|---------|-----------------|
| `GEMINI_API_KEY` | Environment variable | Plain text in process memory |
| `ELARA_FREE_LLM_API_KEY` | Environment variable | Plain text in process memory |
| `ELARA_OLLAMA_URL` | Environment variable | Plain text in process memory |
| `ELARA_MAGNITUDE_URL` | Environment variable | Plain text in process memory |
| `NEONIZE_ACCESS_TOKEN` | Environment variable | Plain text in process memory |
| `ELARA_JWT_SECRET` | Environment variable | Plain text in process memory |

**No OS keyring integration.** No `keyring` module usage. No Windows Credential Manager, OS Keychain, or libsecret (C1).

### 4.4 Secrets in Code

- **Dev fallback JWT secret** in `auth_routes.py:76` — warning marker (S105)
- **No API keys in source code** — all credentials from env
- **No hardcoded tokens** in `server.py` or routes

---

## 5. Authorization & Access Control

### 5.1 Current Model

```
User → JWT (role: admin/editor/viewer) → API routes (advisory)
       → X-API-Key → Service routes
       → Tool tier → ApprovalPolicy → Execution (deterministic)
```

### 5.2 Role Matrix

| Action | admin | editor | viewer |
|--------|-------|--------|--------|
| Chat | ✅ | ✅ | ✅ |
| Create/Edit tasks | ✅ | ✅ | ❌ |
| Approve tools | ✅ | ✅ | ❌ |
| Read-only tools | ✅ | ✅ | ✅ |
| Delete tools | ✅ | ❌ | ❌ |
| Manage users | ✅ | ❌ | ❌ |
| WebSocket /v1/live | ✅ | ✅ | ❌ |
| Config endpoint | ✅ | ❌ | ❌ |

### 5.3 Tool Execution Model

- **Tool tier** (not user role) enforces execution safety
- **Deterministic approval** — token-based, fail-closed
- **Single-use requests** — no replay
- **Action/target binding** — no cross-authorization
- **Session binding** — P2 (not yet implemented)
- **Approval escalation** — P1 (not yet implemented)

### 5.4 Audit Trail

| Event | Logging | Persistence |
|-------|---------|-------------|
| API requests | ✅ (audit_middleware) | `data/audit.log` (JSON Lines) |
| Tool calls | ❌ (A3) | In-memory only |
| Approval decisions | ✅ (ApprovalDecision dataclass) | In-memory only (A2) |
| WebSocket events | ✅ (`/v1/live` stream) | None |

---

## 6. Sandboxing & Isolation

### 6.1 Current State

**❌ NO SANDBOXING.** All tool execution runs with **full user privileges**.

| Component | Mechanism | Status |
|-----------|-----------|--------|
| TerminalTool | `subprocess.run(["powershell", ...])` | No isolation (S1) |
| FileRead/Write/Edit | Direct filesystem access | Full user read/write |
| FileDelete/FileMove | Direct filesystem access | Full user read/write |
| FileList/FileInfo | Direct filesystem access | No sandbox |
| TerminalCommandPolicy | Regex allow-list | Bypass = full access |

### 6.2 Risks (from `SECURITY_RELIABILITY_SPEC.md`)

| Risk | Impact | Likelihood |
|------|--------|------------|
| Terminal command bypass | Full system access | Medium (allow-list bypass possible) |
| Argument injection | Arbitrary command execution | High (given allow-list) |
| File deletion | Data loss | High |
| Task execution without sandbox | Malicious tool payloads | High |
| No process isolation | One task can affect another | Medium |
| No `execute_code` sandbox | Future: arbitrary Python | N/A (not implemented) |

### 6.3 Mitigation (Required for Production)

| Level | Approach | Effort |
|-------|----------|--------|
| **Minimum** | Physical/logical isolation (separate VM/container for ELARA) | S (2h) |
| **Recommended** | Docker backend with `--security-opt no-new-privileges --read-only --tmpfs` | M (10h) |
| **Future** | Windows Job Objects with limits; WASM (`wasmtime`) for code execution | H (26h) |

---

## 7. Data Protection

### 7.1 Data-at-Rest

- **Not encrypted** — all data stores in plaintext
- **File permissions:** Onboarding state 0600, data dir 0700
- **No FIPS-compliant crypto**

### 7.2 Data-in-Transit

- External APIs: HTTPS (Gemini, FreeLLM, edge-tts, WhatsApp API)
- Internal: HTTP only (localhost)
- No DTLS, no mTLS

### 7.3 Data Minimization

- **No telemetry** — no usage data sent externally
- **No analytics** — no crash reports, no error events
- **No conversation content sent to authors** — all provider calls direct
- **No data retention** — manual, no auto-expiry (C4)

### 7.4 Backup Security

- **Backup commands** require stopping ELARA (cold backup)
- **No encrypted backups** — backups are plaintext
- **No backup encryption** — recommend LUKS/BitLocker for full-disk encryption

---

## 8. Security Controls Inventory

### 8.1 Implemented Controls (v0.1.0)

| Control | Location | Verification |
|---------|----------|--------------|
| Password hashing | `auth_routes.py:32-41` | PBKDF2-SHA256, 100k iterations |
| JWT signing | `auth_routes.py:80-88` | HS256, 7-day expiry |
| Role-based permission | `auth_routes.py:143-150` | admin > editor > viewer |
| Tool tier classification | `safety_policy.py` | READ_ONLY / CONTROLLED_WRITE / RESTRICTED |
| Deterministic approval | `approval_policy.py` | Token-based, fail-closed |
| Approval binding | `approval_manager.py` | Action + target |
| Approval single-use | `approval_manager.py` | Consumed on decision |
| Approval expiry | `approval_manager.py` | 5-min default |
| SQLite WAL | `tasks.db`, `checkpoints.db` | WAL mode, crash-safe |
| Atomic task claiming | `repository.py` | `BEGIN IMMEDIATE` |
| File atomic write | `onboarding_consolidated.py:123-130` | Temp + `os.replace()` |
| File permissions | `onboarding_consolidated.py:119-128` | Onboarding state 0600 |
| CORS restriction | `server.py:148-169` | localhost origins by default |
| HTTPS providers | `providers/gemini.py` | Google-genai SDK (TLS) |
| Audit middleware | `server.py:245-278` | Request logging |

### 8.2 Gaps (High Priority)

| Gap | Requirement | Effort |
|-----|-------------|--------|
| Audit log persistence | `AuditWriter` to `data/audit.log` (A1, A2, A3) | M (4h) |
| Credential encryption | Fernet + keyring (C1, C2) | M (6h) |
| Process sandboxing | Job Objects / Docker (S1) | H (8h) |
| Graceful shutdown | SIGTERM handler with checkpoint flush (R2) | H (4h) |
| Session-bound approvals | `ApprovalRequest.session_id` (P2) | H (4h) |
| Rate limiting | `slowapi` middleware (M3) | M (4h) |
| Token rotation | `/admin/rotate` endpoint (C3) | M (4h) |
| Atomic JSON writes | `os.replace()` for memories.json (R3) | S (2h) |
| Periodic WAL checkpoint | PRAGMA wal_checkpoint (R4) | S (1h) |

### 8.3 Gaps (Medium Priority)

| Gap | Requirement | Effort |
|-----|-------------|--------|
| RBAC enforcement on tools | P3 role-based tool access | M (8h) |
| Approval escalation | P1 repeat approvals → elevated scrutiny | M (4h) |
| Log rotation | `RotatingFileHandler` (A5) | S (1h) |
| API cost tracking | `metrics.json` + `/metrics` (M2) | M (4h) |
| Circuit breaker | `tenacity` for provider fallback (M4) | M (4h) |
| Thread supervisor | Monitor + restart background threads (B1) | M (6h) |
| Background health check | Worker + DB liveness (B2) | M (4h) |
| Dead letter queue | Failed tasks → `DEAD_LETTER` (B3) | M (4h) |

### 8.4 Gaps (Low Priority)

| Gap | Requirement | Effort |
|-----|-------------|--------|
| OAuth identity federation | Third-party login (future) | — |
| Client certificate auth | mTLS | — |
| Zero-knowledge architecture | All data encrypted before leaving host | — |

---

## 9. Threat Model

### 9.1 Assumed Trust Boundaries

```
┌─────────────────────────────────────────┐
│  Operator / User (you)                  │
│  - Local machine access                 │
│  - Physical access (if applicable)      │
│  - Admin of OS + process                │
└─────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────┐
│  ELARA Process (same user)              │
│  - File system access                   │
│  - Network access (localhost)           │
│  - Provider API calls (HTTPS)           │
└─────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────┐
│  External Services                      │
│  - Gemini API (internet)                │
│  - Ollama (local/provider)              │
│  - FreeLLM (internet)                   │
│  - WhatsApp (Meta)                      │
└─────────────────────────────────────────┘
```

### 9.2 Threat Scenarios

| Threat | Likelihood | Impact | Mitigations |
|--------|------------|--------|-------------|
| **Unauthorized local user** (same OS user) | High | Critical | Full disk encryption (LUKS); file permissions |
| **API key leakage in env dump** | Medium | High | No memory dumps; container isolation; keyring (C1) |
| **Malicious tool request** (user-initiated) | Medium | High | Deterministic approval; task suspension |
| **Provider API compromise** | Low | Medium | HTTPS only; separate API keys per provider |
| **Audit log tampering** | Medium | High | File permissions; append-only (future) |
| **Scanning of /health or /status** | High | Low | Public by design; no data leakage |
| **WebSocket credential exposure** | Medium | High | Auth required; token in URL (mitigate by auth header) |
| **Onboarding QR leak** | Medium | Medium | QR ephemeral; polling token |
| **Task replay after crash** | High (R1) | Medium | Persisted `DuplicateActionGuard`; atomic checkpoints |
| **Brute-force login** | Medium | High | Rate limiting; account lockout (future) |

### 9.3 Attack Surface Summary

```
Network:           ████████████░░░░  (public endpoints: /health, /status, /chat, /v1/*)
                     ░░░░░░░░░░███░░  (WebSocket: /ws/live, /v1/live)
                     ░░░░░░░░░░████  (onboarding: /onboarding/*—localhost only)
Tools:             █████████████████ (10 registered + 3 unsigned + 5 browser)
Memory:            ████████████████  (memories.json, plaintext)
Tasks:             ████████████████  (tasks.db, plaintext)
Checkpoints:       ████████████████  (checkpoints.db, plaintext)
Audit:             ██░░░░░░░░░░░░░░  (in-memory + optional data/audit.log)
Process:           ████████████████  (full user privileges, no sandbox)
```

---

## 10. Security Checklist (Operator)

### 10.1 Immediate (Before First Use)

- [ ] Change `ELARA_JWT_SECRET` from default (dev fallback)
- [ ] Set `ELARA_API_KEY` for service-to-service auth
- [ ] Configure `ELARA_HOST=127.0.0.1` (do not expose to public)
- [ ] Review `ELARA_CORS_ORIGINS` if needed
- [ ] Set file permissions on data directory (0700)
- [ ] Enable audit logging (`AuditWriter` in `log/audit.py`)
- [ ] Review provider API keys in env

### 10.2 Recommended (Production)

- [ ] Reverse proxy with TLS (nginx/Caddy/Traefik)
- [ ] Rate limiting (`slowapi`) on `/chat` and `/tasks`
- [ ] OS keyring for API keys (C1)
- [ ] Fernet encryption for `memories.json` (C2)
- [ ] Graceful shutdown handler (R2)
- [ ] Persisted duplicate guard (R1)
- [ ] Audit log rotation (A5)
- [ ] Backup encryption + offsite copy
- [ ] File integrity monitoring on `data/`
- [ ] Network firewall (allow localhost only to port 8000)

### 10.3 For Public Exposure

- [ ] TLS termination with cert automation
- [ ] Rate limiting (60 req/min `/chat`, 10 req/min `/tasks`)
- [ ] IP allow-list
- [ ] User authentication for chat
- [ ] Audit logging active
- [ ] Backup retention > 90 days
- [ ] Incident response plan
- [ ] Regular security reviews

---

## 11. Known Vulnerabilities & Workarounds

| ID | Vulnerability | CVSS | Workaround |
|----|---------------|------|------------|
| **ELARA-001** | No encryption at rest | 9.1 (Critical) | Full disk encryption (LUKS/Windows BitLocker) |
| **ELARA-002** | No process sandboxing | 8.8 (High) | Run in container/VM; restrict OS user |
| **ELARA-003** | No audit log persistence | 7.5 (High) | Enable `AuditWriter`; review `data/audit.log` |
| **ELARA-004** | No rate limiting | 6.5 (Medium) | Reverse proxy rate limiting; firewall rules |
| **ELARA-005** | No session binding for approvals | 6.1 (Medium) | Manual review of approvals; correlation with logs |
| **ELARA-006** | JWT expiry 7 days | 5.3 (Medium) | Shorten JWT config; rotate secret |
| **ELARA-007** | No backup encryption | 5.9 (High) | Encrypt backups; use LUKS for offline backups |
| **ELARA-008** | Bootstrap in failure loop | 5.0 (Medium) | Max 5 recovery attempts; restart server |
| **ELARA-009** | No lockout on login | 4.3 (Medium) | Add rate limiting; monitor auth logs |
| **ELARA-010** | WebSocket /v1/live streams logs | 4.7 (Medium) | Disable; use localhost only; no sensitive data in logs |

---

## 12. Compliance Considerations

| Framework | Applicability | Status |
|-----------|---------------|--------|
| **GDPR** | EU data subjects; data controller = operator | N/A (implementer responsibility) |
| **HIPAA** | Healthcare data | Not applicable unless configured |
| **PCI-DSS** | Payment card data | Not applicable (no payment processing) |
| **SOC 2** | Trust services | Not currently scoped |
| **ISO 27001** | Information security | Not currently scoped |

**This software is a tool, not a service.** Compliance is determined by how you configure and operate it.

---

## 13. Future Security Enhancements (Tracked)

Based on `SECURITY_RELIABILITY_SPEC.md` (27 requirements, ~125h):

- **S1-S3:** Sandboxing (Job Objects, Docker, WASM)
- **P1-P4:** RBAC, approval escalation, session binding, env-aware terminal
- **C1-C4:** Keyring, Fernet encryption, token rotation, secure bootstrap
- **R1-R4:** Persisted duplicate guard, graceful shutdown, atomic JSON, WAL checkpoint
- **A1-A5:** Structured audit log, decision persistence, tool call logging, API logging, log rotation
- **M1-M4:** CPU/memory monitoring, cost tracking, rate limiting, circuit breaker
- **B1-B4:** Thread supervisor, background health checks, dead letter queue, concurrent workers

---

## 14. Security Contacts

- **Bug reports:** Open an issue in the ELARA repository (do not disclose publicly)
- **Security patch releases:** Versioned releases with `SECURITY` in changelog
- **Incident response:** Documented in `docs/data-handling.md` §6.2

---

*This document reflects ELARA v0.1.0 security architecture: deterministic approval, three-tier tool policy, JWT + API key auth, localhost binding, plaintext data at rest, no sandboxing, advisory RBAC. High-priority gaps: audit log persistence (A1/A2/A3), encryption at rest (C1/C2), sandboxing (S1), graceful shutdown (R2).*