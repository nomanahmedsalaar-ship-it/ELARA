# ELARA Security Verification Report

**Date:** 2026-11-18 · **Scope:** Read-only checks + live curl tests (no production files modified)
**Server:** `elara-server.service` (systemd --user), running `python -m elara.pc_server`

---

## 1. ELARA_DEV_MODE default (disabled)

**Source checks:**

- `src/elara/api/server.py`: `_DEV_MODE = os.environ.get("ELARA_DEV_MODE", "false").lower() == "true"`
  → default is **`false`**.
- `src/elara/api/server.py` logic: after the public-endpoint exemption, `/v1/*` and `/static/*`
  require a credential (`Bearer` or `X-API-Key` when `ELARA_API_KEY` is set) **unless**
  `if _DEV_MODE and is_localhost:` — i.e. the localhost auth bypass is gated on
  `ELARA_DEV_MODE=true`. The bypass cannot fire in prod/default.
- `ui`/env template `.env.example`: `ELARA_DEV_MODE=false`.

**Live confirmation:** server process environment (`/proc/<pid>/environ`) has
`ELARA_DEV_MODE` **unset** → defaults to `false` at runtime. No restart was required.

**Verdict:** ✅ DEFAULT IS DISABLED.

---

## 2. Live authentication test

Server confirmed running WITHOUT `ELARA_DEV_MODE`:

- `curl http://127.0.0.1:8000/v1/system/metrics` → **401**
  `{"error":"Unauthorized","detail":"Missing credential"}`
- `curl http://127.0.0.1:8000/health` → **200**
  `{"status":"ok","service":"elara"}`

`/health` is a registered public endpoint (`@app.get("/health")` in `server.py:306`) and is
exempt from auth; everything under `/v1/*` is protected and returns 401 without a credential.

**Verdict:** ✅ AUTHENTICATION BLOCKS `/v1/*` while dev mode is off.

---

## 3. LAN protection (bind address)

- `ss -tlnp`:
  `LISTEN 0 2048 127.0.0.1:8000 0.0.0.0:* users:(("python",pid=<live pid>,fd=14))`
  → server binds **127.0.0.1 only**, no `0.0.0.0`.
- `src/elara/pc_server.py:9-10`: `host = os.getenv("ELARA_HOST", "127.0.0.1")` — default is
  localhost-only; `0.0.0.0` only if `ELARA_HOST=0.0.0.0` is set explicitly (documented for
  production), and the running instance has no `ELARA_HOST=0.0.0.0`.
- Note for context: `.env.example` ships `ELARA_HOST=0.0.0.0` (comment: "production only"); the
  live service does not enable it.

**Verdict:** ✅ BOUNDS TO 127.0.0.1 ONLY.

---

## 4. No fake security endpoints

- `grep -r security_guardian_scan src/elara/` → **0 hits** (no fake/phony security endpoint).
- All `@app` routes registered in `src/elara/api/` (no `/v1/security_guardian...` variants exist):

| Route | Module |
|---|---|
| `GET /health`, `GET /status` | server.py |
| `POST /chat`, `WS /ws/live` | server.py |
| `POST /v1/auth/register`, `/auth/login`, `/auth/me`, `/auth/logout` | auth_routes.py |
| `GET/PATCH/DELETE /tasks…`, `/tasks/{id}/approval`, `POST /tasks…` | task_routes.py |
| `POST /v1/tasks/templates…`, `/dependencies` | task_routes.py |
| `GET /v1/cells…`, `/cells/{id}` | cell_routes.py |
| `GET /v1/execution/checkpoints`, `/recoverable`, `/stats` | execution_routes.py |
| `GET /v1/system/metrics`, `/alerts`, `/cells/health-scores`, `/energy-history` | system_routes.py |
| `GET /v1/agents/positions`, `POST /v1/agents/move` | agent_routes.py |
| `GET /v1/improvements/recent`, `/rollback`, `/review` | improvement_routes.py |
| `GET/POST/DELETE /v1/skills…` | skill_routes.py |
| `GET /v1/memory/layers…`, `/working`, `/semantic`, `/consolidate`, `/stats` | memory_routes.py |
| `WS /v1/live`, `WS /v1/visuals/live` | server.py / visual_routes.py |

- **Security Guardian modules exist and are self-contained** (`src/elara/security/`):
  `engine.py` (SecurityEngine), `audit.py`, `blob.py`, `keyring.py`, `migration.py`, `vault.py`,
  `__init__.py` (v1.0.0). They are imported/normal code, never registered as route handlers and
  never exposed as a tool endpoint; the string `"guardian"` appears only inside audit-writer
  log metadata (`key_id: guardian-hmac-v1`), not as an exploitable endpoint. **Verdict: ✅ NO FAKE
  SECURITY ENDPOINT; Guardian modules independent.**

---

## 5. No Hermes branding in UI

- `grep -ic hermes ui/index.html` → **0**
- `grep -ric hermes ui/scripts` → **0** (all files, e.g. main.js: 0)
- Also covered: `ui/scripts/app.js`, `ui/scripts/api.js`, `ui/styles/main.css`, `ui/manifest.json`,
  `ui/galaxy/index.html` — zero matches.

**Verdict:** ✅ ZERO Hermes branding in UI.

---

## 6. Credential hygiene (logging)

Searched `src/elara/` for `logger.*password|/token|secret` (excluding `.venv`):

- `src/elara/api/auth_routes.py:377` — `logger.info("Password changed for migrated admin: %s", email)` → logs the **email only**; no password value.
- `src/elara/api/auth_routes.py:300` — `logger.debug("login guard: user=%r flags=%r", user.get("email"), …)` → logs email + boolean flag; no password/token value.
- `src/elara/skills/pdf/.venv/…/pip/_internal/network/auth.py:97` — logs keyring password retrieval; **external vendored dependency, not ELARA source**.
- No occurrence of `logger.*password(/token|)/value` that would emit a real credential.

**Findings that are not logging but worth noting (dev artifacts):**
- `src/elara/api/.hermes-tmp.hdbUQb` (6.5 KB leftover temp file from a prior Hermes-agent run)
  contains a dev-only auth backend with in-memory seeded user `admin@elara.local` / `password=admin123`
  and a dev JWT secret (`elara-dev-secret-change-me`). Not loaded by the running server (file is
  untracked cruft, pre-existing). **Verdict for task scope: no credentials logged in ELARA source.
  Cleanup recommended before merge (not a security breach in production logs).**

---

## 7. Summary of findings

| # | Check | Result |
|---|-------|--------|
| 1 | ELARA_DEV_MODE default | ✅ Disabled (`false` in `.env.example` and code default) |
| 2 | Live: `/v1/system/metrics` w/o creds | ✅ 401 |
| 2 | Live: `/health` | ✅ 200 |
| 3 | LAN bind | ✅ 127.0.0.1 only |
| 4 | No fake security endpoints (`security_guardian_scan`) | ✅ Zero hits |
| 4 | Security Guardian modules | ✅ Independent (`security/` package) |
| 5 | Hermes branding in UI | ✅ Zero matches |
| 6 | Credential logging | ✅ No passwords/tokens logged in source (dev-artifact note above) |

All verifications completed with actual command output. No production files were modified.
(Not a commit — parent consolidates.)
