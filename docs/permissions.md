# ELARA — User Permissions & Consent

**Effective Date:** 2026-11-21  
**Version:** 1.0.0  
**Project:** ELARA AI Assistant (Self-Hosted)

---

## 1. Authorization Model Overview

ELARA uses a **three-layer authorization model**:

| Layer | Mechanism | Coverage |
|-------|-----------|----------|
| **1. Service-to-Service API** | `ELARA_API_KEY` env var + `X-API-Key` header | `/v1/*`, `/static/*` |
| **2. User Authentication** | JWT (HS256, 7-day expiry) + Bearer token | All authenticated endpoints |
| **3. Tool Execution** | Deterministic approval gates (three-tier policy) | All tool invocations |

---

## 2. Service-to-Service Authentication

### 2.1 ELARA_API_KEY

Set via environment variable (`ELARA_API_KEY`). When set:

- All `/v1/*` and `/static/*` endpoints require an `X-API-Key` header matching the key
- Public endpoints (`/health`, `/docs`, `/openapi.json`, `/redoc`, `/onboarding/*`) remain open
- Dev mode bypass (`ELARA_DEV_MODE=true`) allows localhost to skip auth — **disabled in production**

### 2.2 Header Priority

```
Authorization: Bearer <JWT>          →  user auth (preferred)
X-API-Key: <secret>                 →  service auth (fallback when JWT missing)
(no credentials)                    →  401 Unauthorized (when ELARA_API_KEY set)
```

### 2.3 Audit

Each request is logged to `data/audit.log` via `audit_middleware` (event_type: `api_request`), capturing:
- Actor identity (user id, role, session)
- Request method + path + query
- Status code + duration
- Authenticated flag

---

## 3. User Authentication

### 3.1 Login Flow

```
POST /v1/auth/login
  { "email": "user@example.com", "password": "..." }
    │
    ▼
  / verifies PBKDF2-SHA256 hash (100k iterations, random 16-byte salt)
    │
    ▼
  / issues JWT: { sub: email, role, iat, exp (+ optional sid claim) }
    │  TTL: 7 days
    │
    ▼
  / Client stores JWT in Authorization: Bearer header
```

### 3.2 Password Storage

- **Algorithm:** PBKDF2-SHA256
- **Iterations:** 100,000 (OWASP minimum for SHA-256)
- **Salt:** 16-byte random per password
- **Format:** `pbkdf2_sha256$<salt_hex>$<dk_hex>`

Example: `pbkdf2_sha256$9f2a...$3b7c...`

### 3.3 JWT Claims

| Claim | Description | Notes |
|-------|-------------|-------|
| `sub` | User email | Required, validated |
| `role` | `admin` \| `editor` \| `viewer` | Required, validated |
| `iat` | Issued at | Unix timestamp |
| `exp` | Expiry | 7 days from `iat` |
| `sid` | Session id | Optional, for session binding (P2) |

### 3.4 Role-Based Access Control

| Role | Capabilities | Tool Access |
|------|--------------|-------------|
| **admin** | Full access: all endpoints, all tools, user management | All tools |
| **editor** | Create/edit tasks, request approvals, chat | Controlled-write + restricted tools (requires approval) |
| **viewer** | Read-only: chat, view metrics, view own tasks | Read-only tools only |

**RBAC is currently advisory.** Tool execution always checks the three-tier policy (Section 4). RBAC is enforced at API routes; it is tracked for implementation (P3).

### 3.5 Token Rotation & Revocation

- **JWT:** Stateless; no server-side revocation. Expire after 7 days. To invalidate:
  - Change `ELARA_JWT_SECRET` (invalidates all existing tokens)
  - User logs out (client-side only; no server-brain revocation)
- **API key:** Rotation requires changing `ELARA_API_KEY` and updating all clients
- **No token blacklisting** is implemented (tracked in design)

---

## 4. Tool Safety Policy (Three-Tier)

All tool executions pass through `ToolSafetyPolicy` before execution. The policy is deterministic: it never interprets intent, only matches against rules.

### 4.1 Policy Tiers

| Tier | Tools | Approval Required |
|------|-------|-------------------|
| **READ_ONLY** | CalculatorTool, FileReadTool, FileListTool, FileSearchTool, FileInfoTool | None |
| **CONTROLLED_WRITE** | FileEditTool, FileMoveTool, PatchTool | Yes — user approval via ApprovalManager |
| **RESTRICTED** | TerminalTool (with allow-list), FileDeleteTool | Yes — user approval + TerminalCommandPolicy |

### 4.2 Approval Policy (Deterministic)

The approval mechanism uses **token-based matching**, not semantic understanding:

| Accepted Tokens | Rejected (including semantically similar) |
|-----------------|------------------------------------------|
| `YES` | `OK` |
| `APPROVE` | `SURE` |
| `CONFIRM` | `maybe` |
| `CONFIRMED` | `sure` |
| `GO` | `alright` |
| | `okay` |
| | `yup` |
| | `no` / `deny` (automatic denial) |

**Conditional markers veto everything:** `BUT`, `IF`, `WAIT` — any conditional language in the response prevents approval.

### 4.3 Safety Mechanisms

| Mechanism | Implementation |
|-----------|----------------|
| **Single-use** | Approval request consumed on first decision; cannot be reused |
| **Expiry** | 5-minute default; expired requests auto-rejected |
| **Binding** | Action + target bound to request; no cross-authorization |
| **Session binding** | Future: P2 requires session_id on each request (not yet implemented) |
| **Fail-closed** | Unknown tokens → denial; not "treated as yes" |

### 4.4 Terminal Command Policy

`TerminalCommandPolicy` uses a **permission-based allow-list**:

**Allow-list (PowerShell):**
- `Get-Location`, `Get-ChildItem`, `python`, `pytest`, `git`

**Block-patterns (regex):**
- Piping (`|`), `Invoke-Expression`, `Remove-Item`, `shutdown`, `format`, `disk`
- Commands requiring `ElevationRequired` error mapping

**Limitations:**
- No sandboxing — runs with full user privileges (tracked in `SECURITY_RELIABILITY_SPEC.md` S1)
- No Windows Job Objects, no container isolation
- Allow-list is not configurable at runtime (hardcoded)

---

## 5. User Consent Model

### 5.1 Explicit Consent Requirements

| Feature | Consent Mechanism | Revocation |
|---------|-------------------|------------|
| **WhatsApp linking** | QR scan via `/onboarding/whatsapp/*` | `/onboarding/whatsapp/disconnect` |
| **LLM provider** | Env config; no per-user consent (operator's choice) | Disable provider env var |
| **Tool execution** | Deterministic approval (user clicks approval) | Request expires; no approval = no execution |
| **Audit logging** | Implicit (operator configures `AuditWriter`) | Remove `AuditWriter` middleware; delete `data/audit.log` |
| **First admin account** | Onboarding wizard (admin sets email + password) | Onboarding reset / delete user records |

### 5.2 Consent Recording

**No centralized consent store exists.** Consent is recorded implicitly:

- **WhatsApp:** `data/whatsapp/session.db` stores device JID + status
- **Approvals:** `approval_requests` table in `tasks.db` records decision tokens + timestamps
- **Audit:** `data/audit.log` records who did what, when

**The `ApprovalDecision` dataclass** captures full audit trail (request ID, action, target, user response, token classification, policy result, timestamps) but is **not persisted** (A2: persist to `audit.log` or `audit_decisions` table).

### 5.3 Consent Granularity

- **Current state:** Coarse consent (all-or-nothing providence; binary tool approval)
- **Tracked improvements:**
  - **P1:** Approval escalation policy (repeat approvals → higher scrutiny)
  - **P3:** Role-based tool access (READER/EDITOR/ADMIN granularity)
  - **P4:** Environment-aware terminal policy (dev vs production allow-lists)

---

## 6. Approval Request Lifecycle

```
1. Tool call intercepted by ExecutionBridge
2. SecurityEngine.check(tool_name) → tier classification
3. If controlled/restricted → create ApprovalRequest
4. Request stored in tasks.db (approval_requests table)
5. APPROVAL_REQUIRED returned to caller (execution paused)
6. User provides token (YES/APPROVE/CONFIRM/CONFIRMED/GO)
7. ApprovalManager.validate() → OK (single-use, expires in 5 min)
8. Request marked decided, token consumed
9. Tool executes
10. Decision persisted to audit.log (A2) + audit log (A3)
```

### 6.1 Binding Checks

| Check | Description |
|-------|-------------|
| **Action binding** | Approving file write on `/path/A` cannot authorize `/path/B` |
| **Target binding** | `ApprovalRequest.target` = exact path/command; validated on use |
| **Session binding** | P2: `ApprovalRequest.session_id` must match requester (not yet implemented) |
| **Action uniqueness** | Single-use: request consumed on first decision |

---

## 7. Data Processing Based on Permissions

| Data Category | Processed When | Purpose |
|---------------|----------------|---------|
| **Memories** | All conversations | Context injection for chat + goal processing |
| **Tasks** | Task execution | Goal tracking, step history, approval tracking |
| **Checkpoints** | Task execution | Recovery state |
| **Approval requests** | All controlled tool calls | Security audit trail |
| **Audit log** | All API + tool calls (when enabled) | Forensic analysis, compliance |
| **User accounts** | Registration / login | Identity, role assignment |
| **Provider credentials** | Provider calls | LLM inference (you configure) |

---

## 8. Revocation Procedures

### 8.1 Revoke API Key

```bash
# 1. Change the key in your environment/config
# 2. Restart ELARA server
# 3. Update all clients with the new key
export ELARA_API_KEY="new-secret"
```

### 8.2 Revoke JWT

- Change `ELARA_JWT_SECRET` (invalidates all tokens)
- User re-login required (no server-side blacklist)

### 8.3 Revoke WhatsApp Session

```bash
# Via onboarding UI:
# POST /onboarding/whatsapp/disconnect

# Or manually:
rm data/whatsapp/session.db
```

### 8.4 Revoke User

- **Soft revoke:** Set user role to `viewer`
- **Hard revoke:** Delete user record from `_users` dict (memory) — not persistent in v0.1.0
- **Future:** `/v1/auth/users/{email}/disable` endpoint (planned)

### 8.5 Revoke Provider Credentials

- Revoke via provider's admin console (Google Cloud, etc.)
- Update `ELARA_API_KEY` / `GEMINI_API_KEY` env vars
- Rotate keys per provider policy (at minimum 90 days)

---

## 9. Permission Checking Reference

| Check | Code Location | Behavior |
|-------|---------------|----------|
| API key middleware auth | `src/elara/api/server.py:193-235` | X-API-Key vs `ELARA_API_KEY` |
| JWT decode | `src/elara/api/auth_routes.py:91-99` | HS256, 7-day expiry |
| Password verify | `src/elara/api/auth_routes.py:44-58` | PBKDF2-SHA256, 100k iters |
| Role-based permission | `src/elara/api/auth_routes.py:143-150` | admin > editor > viewer |
| Tool safety policy | `src/elara/tools/safety_policy.py` | Three-tier classification |
| Approval policy | `src/elara/tools/approval_policy.py` | Token-based matching |
| Approval binding | `src/elara/tools/approval_manager.py` | Action + target binding |
| Terminal command policy | `src/elara/tools/terminal_policy.py` | Allow-list + block-patterns |
| Audit middleware | `src/elara/api/server.py:245-278` | Request logging to audit log |

---

## 10. Security & Compliance Notes

- **No RBAC enforcement on tool execution** — tool tier enforces itself; user role only gates API routes
- **No approval escalation** — repeat approvals for same action type trigger no escalated scrutiny (P1)
- **No session binding** — approvals not tied to user session (P2)
- **Terminal runs with full user privileges** — no sandboxing (S1)
- **No credential encryption** — API keys in plaintext env vars (C1-C2)
- **No rate limiting** — `/chat` and `/tasks` have no throttle (M3)

---

*This document reflects ELARA v0.1.0 authorization model: deterministic approval, three-tier tool policy, JWT + API key auth, advisory RBAC, no sandboxing, no encryption at rest.*