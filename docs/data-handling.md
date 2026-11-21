# ELARA — Data Handling & Retention

**Effective Date:** 2026-11-21  
**Version:** 1.0.0  
**Project:** ELARA AI Assistant (Self-Hosted)

---

## 1. Data Stores Inventory

ELARA persists data to the local filesystem under `$ELARA_DATA_DIR` (default: `./data/`). All stores are **unencrypted at rest** in v0.1.0.

| Store | Format | Path | Engine | Encryption | Backup Strategy |
|-------|--------|------|--------|------------|-----------------|
| **Memories** | JSON Lines | `data/memories.json` | `MemoryStore` | ❌ None | Manual copy / `rsync` |
| **Tasks** | SQLite WAL | `data/tasks.db` | `TaskStore` | ❌ None | `.backup` command / WAL copy |
| **Checkpoints** | SQLite WAL | `data/checkpoints.db` | `CheckpointStore` | ❌ None | `.backup` command / WAL copy |
| **Bootstrap State** | JSON | `data/bootstrap_state.json` | `BootstrapManager` | ❌ None | Manual copy |
| **Onboarding State** | JSON | `data/onboarding_state.json` | Onboarding engine | ❌ None (0600 perms) | Manual copy |
| **WhatsApp Session** | SQLite | `data/whatsapp/session.db` | neonize/whatsmeow | ❌ None | Manual copy |
| **Audit Log** | JSON Lines | `data/audit.log` | `AuditWriter` | ❌ None | RotatingFileHandler (10MB × 5) |
| **Metrics** | JSON | `data/metrics.json` | (planned) | ❌ None | Manual copy |

---

## 2. Detailed Store Schemas

### 2.1 Memories (`data/memories.json`)

```jsonl
{"id": "mem_abc123", "type": "episodic", "content": "User asked about weather in Karachi", "metadata": {"task_type": "normal_chat", "provider": "gemini", "timestamp": "2026-11-21T10:30:00Z"}, "embedding": null}
{"id": "mem_def456", "type": "semantic", "content": "Karachi is a city in Pakistan", "metadata": {"source": "web_search", "confidence": 0.9}, "embedding": [0.1, -0.3, ...]}
```

- **Append-only** — new memories added via `MemoryStore.write()`
- **No automatic deduplication** — identical content creates duplicate entries
- **No TTL** — memories persist until explicit deletion
- **Search** — `MemoryRetriever.search()` does keyword + vector (if embeddings enabled) search

### 2.2 Tasks (`data/tasks.db`)

```sql
-- Core tables (WAL mode enabled)
CREATE TABLE tasks (
    id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,           -- pending, running, completed, failed, cancelled, waiting_approval
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    execution_plan TEXT,            -- JSON serialized plan
    current_step INTEGER DEFAULT 0,
    result TEXT,                    -- JSON serialized result
    error TEXT,
    approval_request_id TEXT,       -- FK to approval_requests
    idempotency_key TEXT UNIQUE     -- for duplicate guard (R1)
);

CREATE TABLE approval_requests (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    arguments TEXT NOT NULL,        -- JSON
    action TEXT NOT NULL,           -- write, delete, execute, etc.
    target TEXT NOT NULL,           -- file path, command, etc.
    status TEXT NOT NULL,           -- pending, approved, denied, expired
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,       -- 5 min default
    decision_token TEXT,            -- YES/APPROVE/CONFIRM/GO
    decided_at TEXT,
    decided_by TEXT                 -- session/user id (P2)
);

-- Indexes
CREATE INDEX idx_tasks_status ON tasks(status);
CREATE INDEX idx_tasks_idempotency ON tasks(idempotency_key);
CREATE INDEX idx_approvals_task ON approval_requests(task_id);
```

- **WAL journal mode** — crash-safe concurrent reads/writes
- **Atomic transitions** — `BEGIN IMMEDIATE` prevents duplicate task claiming
- **State machine** — Enforced in `TaskStore.claim_task()`, `complete_task()`, `fail_task()`

### 2.3 Checkpoints (`data/checkpoints.db`)

```sql
CREATE TABLE checkpoints (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    step_index INTEGER NOT NULL,
    step_tool_name TEXT NOT NULL,
    step_arguments TEXT NOT NULL,   -- JSON
    execution_state TEXT NOT NULL,  -- JSON serialized ExecutionState
    created_at TEXT NOT NULL,
    idempotency_key TEXT            -- for R1 integration
);

CREATE TABLE duplicate_actions (
    idempotency_key TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    step_index INTEGER NOT NULL,
    executed_at TEXT NOT NULL,
    result_summary TEXT             -- JSON
);
```

- **Checkpoint before each step** — enables exact-step recovery
- **DuplicateActionGuard** — currently in-memory only (lost on restart); R1 requires persistence here

### 2.4 Bootstrap State (`data/bootstrap_state.json`)

```json
{
  "started_at": "2026-11-21T10:00:00Z",
  "updated_at": "2026-11-21T10:05:00Z",
  "completed_stages": ["dependencies", "config", "data_dirs"],
  "current_stage": "providers",
  "recovery_count": 210,
  "last_error": null,
  "hardware_profile": {"cpu_cores": 8, "ram_gb": 16, "gpu": "NVIDIA RTX 3080"}
}
```

- **Recovery count: 210** — indicates bootstrap instability (see `SECURITY_RELIABILITY_SPEC.md` C4)
- **No atomic write** — current implementation uses direct `json.dump()` (R3: use `os.replace()`)

### 2.5 Onboarding State (`data/onboarding_state.json`)

```json
{
  "created_at": "2026-11-21T10:00:00Z",
  "updated_at": "2026-11-21T10:02:00Z",
  "completed_at": null,
  "first_admin": {"email": "admin@example.com", "name": "Admin", "role": "admin"},
  "providers": {"ollama_url": "http://127.0.0.1:11434", "default_model": "llama3.3:latest"},
  "whatsapp": {"device_jid": "123456789@s.whatsapp.net", "status": "linked"},
  "steps": {"welcome": true, "admin": true, "providers": true, "whatsapp": true, "done": false},
  "current_step": "whatsapp",
  "error": null,
  "require_password_change": false
}
```

- **File permissions:** 0600 (owner read/write only) via `os.chmod(tmp, 0o600)` before `os.replace()`
- **Directory permissions:** 0700 via `os.chmod(path.parent, 0o700)`
- **Atomic write:** temp file + `os.replace()` — crash-safe

### 2.6 WhatsApp Session (`data/whatsapp/session.db`)

- Managed by `neonize` / `whatsmeow` Go library
- Stores: device JID, encryption keys, noise protocol state, contact cache
- **Device JID** exposed via `/onboarding/whatsapp/status` and onboarding state
- **No ELARA-level encryption** — relies on filesystem permissions

### 2.7 Audit Log (`data/audit.log`)

```jsonl
{"timestamp": "2026-11-21T10:30:00.123Z", "event_type": "api_request", "actor": {"type": "user", "id": "admin@example.com", "session": "sid_abc", "role": "admin"}, "action": "POST /v1/tasks/123/approval", "target": "POST /v1/tasks/123/approval ", "outcome": {"status_code": 200, "duration_ms": 45.2, "authenticated": true}}
{"timestamp": "2026-11-21T10:30:01.456Z", "event_type": "approval_decision", "actor": {"type": "user", "id": "admin@example.com", "session": "sid_abc", "role": "admin"}, "action": "approve", "target": "file_write:/home/user/docs/note.md", "outcome": {"request_id": "req_xyz", "decision_token": "APPROVE", "policy_result": "approved"}}
{"timestamp": "2026-11-21T10:30:02.789Z", "event_type": "tool_call", "actor": {"type": "user", "id": "admin@example.com", "session": "sid_abc", "role": "admin"}, "action": "file_write", "target": "/home/user/docs/note.md", "outcome": {"success": true, "duration_ms": 12.3, "bytes_written": 2048}}
```

- **Enabled via** `AuditWriter` (see `src/elara/log/audit.py`)
- **Rotation:** `RotatingFileHandler` — 10 MB max, 5 backups (A5)
- **Never breaks API** — errors swallowed in middleware (see `server.py:274-276`)

---

## 3. Data Flow Summary

```
User Message
    │
    ▼
┌─────────────────────────────────────┐
│ ElaraCore.process()                 │
│  ├─ MemoryRetriever.search()        │──► memories.json (read)
│  ├─ TaskRouter.route()              │
│  │   ├─ direct_chat ──► Provider    │──► External API (Gemini/Ollama/...)
│  │   └─ goal ──► AgentOrchestrator  │
│  │        ├─ ExecutionPlanner       │
│  │        ├─ ExecutionService       │
│  │        │   ├─ SecurityEngine.check()   │──► safety_policy.py (in-memory)
│  │        │   ├─ ApprovalManager.require()│──► approval_requests (tasks.db)
│  │        │   └─ ToolExecutor.execute()   │──► memories.json (write), tasks.db (write)
│  │        └─ CheckpointStore.save()       │──► checkpoints.db (write)
│  └─ MemoryStore.write()             │──► memories.json (write)
└─────────────────────────────────────┘
```

---

## 4. Retention Policies

### 4.1 Current (v0.1.0) — Manual Only

| Data | Retention | Cleanup Mechanism |
|------|-----------|-------------------|
| Memories | Indefinite | Manual: `MemoryStore.delete(id)` or edit JSON |
| Tasks | Indefinite | Manual: SQL `DELETE FROM tasks WHERE ...` |
| Checkpoints | Task lifetime + recovery | Auto: deleted on task completion (configurable) |
| Approval requests | 5 min expiry | Auto: `ApprovalManager` cleans expired on each call |
| Bootstrap state | Indefinite | Overwritten each run |
| Onboarding state | Until complete + reset | Manual: `/onboarding/reset` |
| WhatsApp session | Until disconnect | `/onboarding/whatsapp/disconnect` |
| Audit logs | Indefinite | RotatingFileHandler (size-based) |

### 4.2 Recommended Automated Policies (Implement per Your Requirements)

```python
# Example: Daily cleanup job (add to scheduler)
def cleanup_old_data():
    # Memories older than 1 year (if not pinned)
    cutoff = datetime.now() - timedelta(days=365)
    MemoryStore.delete_older_than(cutoff, exclude_pinned=True)

    # Completed tasks older than 90 days
    TaskStore.archive_completed_older_than(days=90)

    # Checkpoints for completed tasks older than 7 days
    CheckpointStore.purge_completed_task_checkpoints(days=7)

    # Audit logs: RotatingFileHandler handles rotation
```

---

## 5. Backup & Recovery

### 5.1 Backup Commands

```bash
# SQLite WAL-safe backup (online, no locks)
sqlite3 data/tasks.db ".backup 'backups/tasks_$(date +%F).db'"
sqlite3 data/checkpoints.db ".backup 'backups/checkpoints_$(date +%F).db'"
sqlite3 data/whatsapp/session.db ".backup 'backups/whatsapp_$(date +%F).db'"

# JSON files (atomic copy)
cp data/memories.json "backups/memories_$(date +%F).json"
cp data/bootstrap_state.json "backups/bootstrap_$(date +%F).json"
cp data/onboarding_state.json "backups/onboarding_$(date +%F).json"

# Full data directory (cold backup - stop ELARA first)
tar -czf "backups/elara_data_$(date +%F).tar.gz" data/
```

### 5.2 Recovery Procedures

| Scenario | Recovery Steps |
|----------|----------------|
| **Corrupted memories.json** | Restore from backup; or delete (empty memory) — ELARA recreates on next write |
| **Corrupted tasks.db** | Restore from `.backup`; run `POST /bootstrap/recover` |
| **Corrupted checkpoints.db** | Restore from `.backup`; running tasks may need manual restart |
| **Lost API keys** | Re-set env vars (`GEMINI_API_KEY`, etc.); restart server |
| **Lost JWT secret** | All tokens invalidated; users must re-login; set new `ELARA_JWT_SECRET` |
| **WhatsApp session lost** | Run `/onboarding/whatsapp/disconnect` then `/onboarding/whatsapp/retry` |
| **Bootstrap loop (recovery_count high)** | Delete `bootstrap_state.json`; restart (clean bootstrap) |

---

## 6. Data Export / Portability

### 6.1 User Data Export (GDPR Art. 20)

```python
# Export all data for a user session
def export_user_data(user_email: str) -> dict:
    return {
        "memories": [m for m in MemoryStore.all() if m.metadata.get("user") == user_email],
        "tasks": TaskStore.get_by_user(user_email),  # requires user_id column (future)
        "approvals": ApprovalStore.get_by_user(user_email),
        "account": AuthStore.get_user(user_email),  # email, name, role, created_at
        "onboarding": OnboardingState.load() if OnboardingState.first_admin_email == user_email else None,
    }
```

### 6.2 Full Instance Export

```bash
# Complete portable backup
mkdir -p export_$(date +%F)
cp -r data/ export_$(date +%F)/
cp .env export_$(date +%F)/  # includes API keys — handle securely
tar -czf "elara_export_$(date +%F).tar.gz" export_$(date +%F)/
```

---

## 7. Secure Deletion

When you need to irreversibly remove data:

| Data | Secure Deletion Method |
|------|------------------------|
| **JSON files** | `shred -n 3 data/memories.json && rm data/memories.json` |
| **SQLite databases** | `sqlite3 data/tasks.db "PRAGMA secure_delete=ON; VACUUM;"` then `shred` |
| **WhatsApp session** | `/onboarding/whatsapp/disconnect` + `shred data/whatsapp/session.db` |
| **Audit logs** | `shred data/audit.log*` (includes rotated backups) |
| **Memory (RAM)** | Restart ELARA process; OS reclaims pages |

**Note:** On SSDs, `shred` may not guarantee physical erasure due to wear leveling. Use full-disk encryption (LUKS, BitLocker, FileVault) for defense in depth.

---

## 8. Configuration Reference

### 8.1 Environment Variables Affecting Data

| Variable | Default | Affects |
|----------|---------|---------|
| `ELARA_DATA_DIR` | `./data` | Root for all data stores |
| `ELARA_ONBOARDING_ENABLED` | `true` | Onboarding wizard availability |
| `ELARA_API_KEY` | (empty) | Service-to-service auth for `/v1/*` |
| `ELARA_JWT_SECRET` | dev fallback | JWT signing (CHANGE IN PRODUCTION) |
| `ELARA_DEV_MODE` | `false` | Localhost auth bypass for `/v1/*` |
| `ELARA_CORS_ORIGINS` | localhost ports | CORS policy |
| `ELARA_HOST` | `127.0.0.1` | Bind address (0.0.0.0 = public) |
| `ELARA_PORT` | `8000` | HTTP port |

### 8.2 Provider Credentials (Never Stored in Data Dir)

| Variable | Used By | Rotation |
|----------|---------|----------|
| `GEMINI_API_KEY` | Gemini provider | Manual (Google Cloud Console) |
| `ELARA_FREE_LLM_API_KEY` | FreeLLM provider | Provider-specific |
| `ELARA_OLLAMA_URL` | Ollama provider | N/A (local service) |
| `ELARA_MAGNITUDE_URL` | Magnitude provider | N/A (local service) |
| `NEONIZE_ACCESS_TOKEN` / `ELARA_WHATSAPP_ACCESS_TOKEN` | WhatsApp worker | Worker restart required |

---

## 9. Compliance Checklist

- [ ] **Data inventory** complete (this document)
- [ ] **Retention schedule** defined and automated
- [ ] **Backup strategy** tested (restore drill quarterly)
- [ ] **Encryption at rest** implemented (track `SECURITY_RELIABILITY_SPEC.md` C2)
- [ ] **Access logging** enabled (`AuditWriter` active)
- [ ] **Breach response plan** documented
- [ ] **DPA** executed if processing for third parties
- [ ] **Data subject request** procedure documented
- [ ] **Secure deletion** procedure tested

---

*This document reflects ELARA v0.1.0 actual data stores: JSON + SQLite WAL, unencrypted, localhost-bound, no telemetry, manual retention. Encryption at rest (C2) and persisted duplicate guard (R1) are tracked in `SECURITY_RELIABILITY_SPEC.md`.*