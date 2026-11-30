# Workstream C — Authentication & Role-Based Authorization

**Effective Date:** 2026-11-26  \n**Version:** 1.0.0  \n**Project:** ELARA AI Assistant (Self-Hosted)

## Summary

This documentation describes the Workstream C changes for Authentication and role-based authorization. The primary goals were:

1. **Remove dev JWT fallback secret** — enforce `ELARA_JWT_SECRET` in all environments
2. **RBAC with READER/EDITOR/ADMIN roles** — replace `viewer` with `reader`
3. **/tasks/{id}/approval validation** — require `session_id` + `user_id` in the request
4. **Rate limiting** — per-session + per-IP sliding-window limits
5. **CORS restriction** — no wildcard origins with credentials
6. **Password change on first login** — migrated accounts must change password

---

## 1. JWT Requirements

### 1.1 Secret Configuration

- **Environment variable:** `ELARA_JWT_SECRET`
- **Algorithm:** HS256 (HMAC with SHA-256)
- **Token lifetime:** 7 days (`exp = iat + 7*24*60*60`)
- **Key claims:**
  - `sub` — user email (required)
  - `role` — role string (`admin`, `editor`, `reader`)
  - `iat` — issued-at timestamp
  - `exp` — expiration timestamp
  - `sid` — session ID (optional, used for rate limiting)

### 1.2 Enforcement

The `_get_jwt_secret()` function in `src/elara/api/auth_routes.py` raises `RuntimeError` if `ELARA_JWT_SECRET` is not set. There is **no dev fallback** — tokens cannot be signed or verified without an explicit secret.

**Generating a secret:**
```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
export ELARA_JWT_SECRET="$(python3 -c "import secrets; print(secrets.token_hex(32))")"
```

---

## 2. Role-Based Access Control (RBAC)

### 2.1 Roles

| Role | Description |
|------|-------------|
| `admin` | Full access; can create other admins; can approve all tasks |
| `editor` | Can edit tasks, approve tasks, access voice endpoints |
| `reader` | Read-only access to tasks and data |

### 2.2 Permission Helper

The `has_permission(role, required)` function in `auth_routes.py` implements the permission matrix:

```python
def has_permission(role: str | None, required: str) -> bool:
    if role == "admin":
        return True
    if role == "editor" and required in ("editor", "reader"):
        return True
    if role == "reader" and required == "reader":
        return True
    return False
```

### 2.3 Permission Matrix

| Action | admin | editor | reader |
|--------|-------|--------|--------|
| Create task | ✅ | ❌ | ❌ |
| Read tasks | ✅ | ✅ | ✅ |
| Approve task | ✅ | ✅ | ❌ |
| Edit task | ✅ | ❌ | ❌ |
| Voice endpoints | ✅ | ✅ | ❌ |
| Register users | ✅ | ❌ | ❌ |

### 2.4 Role Enforcement Points

- **JWT decode:** `_decode_access_token()` validates the token and extracts claims
- **Route-level:** `get_current_user()` dependency validates Bearer token presence and claims
- **Approval endpoint:** `/tasks/{id}/approval` enforces editor role on the JWT
- **Voice endpoints:** `_voice_auth_required()` requires editor/admin role
- **WebSocket `/v1/visuals/live`:** role check before accepting connection

---

## 3. /tasks/{id}/approval — session_id + user_id Validation

### 3.1 Endpoint

```
POST /tasks/{task_id}/approval
```

### 3.2 Request Body

```json
{
  "response": "yes",
  "session_id": "abc123-def456",
  "user_id": "user@example.com"
}
```

- `response` (required): `"yes"` or `"no"` (also accepts `"approved"` / `"denied"`)
- `session_id` (required): session identifier for the approval
- `user_id` (required): account email of the approver

### 3.3 Validation Flow

1. **Check presence:** `session_id` and `user_id` must both be provided (400)
2. **JWT validation:** Extract Bearer token from `Authorization` header, decode via `_decode_access_token()`
3. **User match:** JWT `sub` claim must equal `user_id` in the request (403)
4. **Role check:** JWT `role` must have at least `editor` permission (403)
5. **Task validation:** Task must exist and be in `WAITING_APPROVAL` state (404/409)

### 3.4 Rate Limiting

The approval endpoint is decorated with `@rate_limit()`, applying:
- **Per-IP limit:** key = `ip:{client_host}`
- **Per-session limit:** key = `session:{session_key}` (sid from JWT, or X-API-Key, or IP)

---

## 4. Rate Limiting Implementation

### 4.1 Algorithm: Sliding Window

Rate limiting uses a sliding window algorithm tracking timestamps per key. Limits are configurable via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `ELARA_RATE_LIMIT_MAX` | 100 | Max requests per window |
| `ELARA_RATE_LIMIT_WINDOW` | 60 | Window duration in seconds |

### 4.2 Keys

| Scope | Key Format | Source |
|-------|-----------|--------|
| IP | `ip:{client_host}` | `request.client.host` |
| Session | `session:{sid}` | JWT `sid` claim, or `X-API-Key`, or IP fallback |

### 4.3 Decorator Usage

```python
from elara.api.auth_routes import rate_limit

@app.post("/tasks/{task_id}/approval")
@rate_limit(max_requests=50, window_seconds=60)
def approve_task_endpoint(...):
    ...
```

### 4.4 Response

- On limit exceeded: `429 Too Many Requests` with detail message
- `_is_rate_limited()` checks without side effects; `_record_rate_limit()` records the request

---

## 5. CORS Restriction

### 5.1 Current Configuration

- **Allowed origins:** Configured via `ELARA_CORS_ORIGINS` env var, default is localhost-only
- **Credentials:** `allow_credentials=True`
- **Methods:** `["*"]` (methods can remain wildcard)
- **Headers:** `["*"]` (headers can remain wildcard)

### 5.2 Constraint

- **Forbidden:** `allow_origins=["*"]` with `allow_credentials=True` (browsers reject this)
- **Allowed:** Explicit origin list (default: localhost + 127.0.0.1 on common ports)
- **Override:** `ELARA_CORS_ORIGINS="http://127.0.0.1:8000,http://myapp:8000"`

### 5.3 Configuration

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,  # never ["*"] when credentials allowed
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

---

## 6. Password Change on First Login

### 6.1 Migrated Accounts

Accounts created by the legacy migration script are flagged with `password_change_required = True`.

### 6.2 Login Guard

The `/v1/auth/login` endpoint checks `password_change_required` and rejects with 403 if True:

```python
if user.get("password_change_required"):
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Password change required. Use POST /v1/auth/change-password to set a new password.",
    )
```

### 6.3 Password Change Endpoint

```
POST /v1/auth/change-password
```

```json
{
  "email": "user@example.com",
  "current_password": "old-password",
  "new_password": "new-password"
}
```

### 6.4 Password Hashing

- Algorithm: PBKDF2-SHA256 with 100,000 iterations
- Salt: 16-byte random salt (hex-encoded)
- Format: `pbkdf2_sha256${salt}${hash_hex}`

---

## 7. File Changes Summary

| File | Changes |
|------|---------|
| `src/elara/api/auth_routes.py` | Removed dev JWT fallback; RBAC role rename `viewer`→`reader`; added rate limiter decorator + helpers; documented JWT requirements |
| `src/elara/api/task_routes.py` | Added `session_id` + `user_id` to `ApprovalRequest`; added session/user validation in `approve_task_endpoint`; added `@rate_limit()` decorator; added imports (`Request`, `JWTError`) |
| `docs/workstream-c-auth-rbac.md` | **Created** — this documentation |

---

## 8. Acceptance Criteria

- [x] `ELARA_JWT_SECRET` must be set; no dev fallback secret exists
- [x] Roles renamed: `viewer` → `reader` (pattern `^(admin|editor|reader)$`)
- [x] `has_permission()` supports READER/EDITOR/ADMIN role checks
- [x] `/tasks/{id}/approval` requires `session_id` + `user_id` in request
- [x] Approval endpoint validates JWT session matches `user_id`
- [x] Approval endpoint requires editor/admin role
- [x] Rate limiting applied per-IP and per-session (sliding window)
- [x] CORS: no wildcard origins with credentials
- [x] Migrated accounts require password change before login
- [x] All changes compile and tests pass

---

## 9. Known Limitations (Future Work)

- Not yet persistent: rate limit state is in-memory (per worker)
- Not yet Redis-backed across multiple API workers
- No account lockout after repeated failed login attempts
- No MFA enumeration
- JWT secret rotation requires re-login for all users
