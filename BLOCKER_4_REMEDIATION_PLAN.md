# Blocker 4 Remediation Plan: Default Admin Seed at Import Time

## 1. Exact File Paths + Line Ranges (Where Default Admin Is Seeded)

| File | Lines | Description |
|------|-------|-------------|
| `src/elara/api/auth_routes.py` | **67–79** | `_ensure_default_users()` function definition and module-level call |
| `src/elara/api/auth_routes.py` | **68–77** | `_ensure_default_users()` — seeds `admin@elara.local` / `admin123` with `role=admin` |
| `src/elara/api/auth_routes.py` | **79** | `_ensure_default_users()` — executes **at import time**, before any route registration |
| `src/elara/api/server.py` | **153, 159** | `auth_routes` imported and `register_auth_routes(app)` called; import triggers the seed |

**Execution order at server startup:**
1. `server.py` imports `auth_routes` (line 153) → module loads → `_ensure_default_users()` runs (line 79)
2. `register_auth_routes(app)` called (line 159) — by this point the default admin already exists

---

## 2. Proposed Fix

### 2.1 Remove the Import-Time Seed
**File:** `src/elara/api/auth_routes.py`

- **Delete lines 67–79** (the `_ensure_default_users()` function + its module-level call)
- **Result:** `import auth_routes` leaves `_users = {}` (empty dict)

### 2.2 Gate Admin Creation Behind Existing Admin Auth
The register endpoint **already blocks unauthenticated admin creation** (lines 171–176):
```python
if request.role == "admin":
    raise HTTPException(
        status_code=403,
        detail="Admin registration requires existing admin authorization. Contact an administrator.",
    )
```
This is correct — keep it.

### 2.3 Add Explicit Admin Bootstrap Path (Optional, for First-Run)
If first-run admin bootstrap is desired, add a **new guarded endpoint** or **CLI command** that:
- Requires `ELARA_ADMIN_BOOTSTRAP=1` env var (or a one-time token)
- Only works when `_users` is empty (no admins exist yet)
- Creates the first admin with a password from `ELARA_ADMIN_PASSWORD` (required, no default)
- Self-disables after first use

**Recommended approach:** CLI command `elara admin create --password <strong>` (new file `src/elara/cli/commands/admin_cmd.py`) that:
- Loads `auth_routes._users` directly (or calls an internal helper exposed by `auth_routes`)
- Checks `len([u for u in _users.values() if u["role"] == "admin"]) == 0`
- Hashes provided password, inserts admin
- Logs success; operator deletes the command or disables via config after use

---

## 3. Migration Path for Existing Deployments

| Scenario | Action |
|----------|--------|
| **Fresh deploy (no data dir)** | No migration needed — admin created via new CLI/bootstrap path |
| **Existing deploy WITH default admin** (`admin@elara.local` exists) | Run migration script **once** that:<br>1. Detects default admin by email + known password hash (`admin123`)<br>2. **Forces password rotation** on next login (sets `password_change_required=true` flag)<br>3. Logs warning; operator must change password |
| **Existing deploy WITH custom admin(s)** | No action — migration script is a no-op |

### Migration Script: `scripts/migrate_default_admin.py`
```python
#!/usr/bin/env python3
"""One-time migration: flag default admin for forced password change."""
import sys
sys.path.insert(0, "src")
from elara.api.auth_routes import _users, _users_lock, _verify_password

DEFAULT_EMAIL = "admin@elara.local"
DEFAULT_PASS  = "admin123"

with _users_lock:
    user = _users.get(DEFAULT_EMAIL)
    if user and _verify_password(DEFAULT_PASS, user["password"]):
        user["password_change_required"] = True
        user["migrated_from_default"] = True
        print(f"[migrate] Flagged {DEFAULT_EMAIL} for forced password rotation")
    else:
        print("[migrate] Default admin not present or already rotated; no action")
```

**Deploy steps:**
1. Deploy new code (seed removed)
2. Run `python scripts/migrate_default_admin.py` against live data dir
3. Next login by default admin → server returns `403` with `detail="Password change required"` + endpoint `/v1/auth/change-password` (to be added)

---

## 4. Measurable Acceptance Tests

| # | Test | Location | Expected Result |
|---|------|----------|-----------------|
| **A1** | `test_no_default_admin_at_import` | `tests/api/test_auth_routes.py` | `import auth_routes; assert auth_routes._users == {}` |
| **A2** | `test_admin_registration_forbidden_without_auth` | `tests/api/test_auth_routes.py` | `POST /v1/auth/register` with `role=admin` → `403` |
| **A3** | `test_admin_creation_requires_existing_admin` | `tests/api/test_auth_routes.py` | Login as admin → `POST /v1/auth/register` with `role=admin` + admin JWT → `201` |
| **A4** | `test_cli_admin_create_first_run` | `tests/cli/test_admin_cmd.py` | `elara admin create --password StrongPass1!` → admin created, login works |
| **A5** | `test_cli_admin_create_fails_when_admin_exists` | `tests/cli/test_admin_cmd.py` | Second run → error "Admin already exists" |
| **A6** | `test_migration_flags_default_admin` | `tests/scripts/test_migrate_default_admin.py` | Migration script sets `password_change_required=true` on default admin |
| **A7** | `test_forced_password_change_on_login` | `tests/api/test_auth_routes.py` | Login with migrated default admin → `403` + redirect to change-password |
| **A8** | `test_literal_admin123_removed_from_source` | `grep -r "admin123" src/` | Zero matches in source (tests may reference for negative cases) |

---

## 5. Risks

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| **R1: Lockout** — No admin exists after seed removal, operator forgets to run bootstrap | Medium | Critical | Document bootstrap in README + `elara doctor` warns if zero admins |
| **R2: Existing deployments break** — Default admin stops working after upgrade | High (certain) | High | Migration script (A6/A7) + clear upgrade notes |
| **R3: Weak passwords** — Operator sets `admin123` again via CLI | Low | High | Enforce min entropy in CLI (`len>=12`, mixed case, digit, symbol) |
| **R4: Bootstrap endpoint abuse** — If env-var-guarded endpoint left enabled | Low | Critical | Self-disable after first use; log audit event |
| **R5: Test drift** — Existing tests may import `auth_routes` expecting seed | Medium | Medium | Update all tests; CI fails fast |
| **R6: In-memory loss on restart** — Still no persistence (separate issue) | N/A | Medium | Out of scope for Blocker 4; tracked in FIND-004 |

---

## Summary of Changes (Read-Only Plan)

| File | Change |
|------|--------|
| `src/elara/api/auth_routes.py` | Delete lines 67–79 (`_ensure_default_users` + call) |
| `src/elara/cli/commands/admin_cmd.py` | **New** — `elara admin create` command |
| `src/elara/cli/main.py` | Register `admin_cmd` subparser |
| `scripts/migrate_default_admin.py` | **New** — one-time migration script |
| `tests/api/test_auth_routes.py` | Add A1–A3, A7 |
| `tests/cli/test_admin_cmd.py` | **New** — add A4–A5 |
| `tests/scripts/test_migrate_default_admin.py` | **New** — add A6 |
| `README.md` / `UPGRADE.md` | Document bootstrap + migration steps |

No code changes made — this is the plan only.