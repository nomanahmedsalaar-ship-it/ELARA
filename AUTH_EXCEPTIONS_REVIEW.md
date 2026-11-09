# Authentication Exceptions Review — ELARA API (v1 surface)

**Scope:** Authentication/Authorization enforcement across `elara.api` (FastAPI server).
**Deliverable:** List of authentication exceptions + security assessment + acceptance criteria.
**Action:** Read-only review. No code changes.

---

## 1. Authentication boundary (what is *supposed* to be protected)

- **Service-level gate:** `api_key_middleware` in `server.py` requires `X-API-Key` == `ELARA_API_KEY` for every path starting with `/v1/` or `/static/`.
- **User-level gate:** `get_current_user` in `auth_routes.py` validates a JWT (`Authorization: Bearer`) or an `X-API-Key` fallback against the in-memory user store. Only wired into `/v1/auth/me`.

All other route modules (`cell_routes`, `task_routes`, `memory_routes`, `execution_routes`, `system_routes`, `agent_routes`, `improvement_routes`, `skill_routes`, `visual_routes`) expose their `/v1/*` endpoints **without any per-endpoint auth check** — they inherit only the optional middleware.

---

## 2. Authentication exceptions (paths NOT protected)

| # | Path(s) | Why exempt | Protected by what |
|---|---------|-----------|-------------------|
| 1 | `/health` | Health probe | None |
| 2 | `/docs`, `/openapi.json`, `/redoc` | Docs | None |
| 3 | `/v1/auth/register`, `/v1/auth/login` | Auth bootstrap (public by design) | None |
| 4 | `/v1/auth/me` | Identity check | JWT (`Authorization: Bearer`) or any `X-API-Key` (no validation) |
| 5 | `/chat`, `/status` | — | **None — outside middleware prefix entirely** |
| 6 | `/ws/live`, `/v1/live` | — | **None — WebSockets bypass HTTP middleware** |
| 7 | **All other `/v1/*` and `/static/*`** | Conditional exemption: only when `ELARA_API_KEY` **is set** | `X-API-Key` **if** env var present |

**Critical detail:** Exception #7 is a *conditional* exemption — the middleware does `if _API_KEY and path.startswith(...)`: when `ELARA_API_KEY` is **unset** (the default local-dev startup: `pc_server.py` binds `0.0.0.0:8000` with no key), **every** `/v1/*` route including `/v1/auth/*`, `/v1/cells`, `/v1/voice/*`, `/v1/visuals/*`, `/v1/tasks/*`, `/v1/memory/*`, `/v1/system/*`, `/v1/agents/*`, `/v1/execution/*`, `/v1/skills/*` becomes completely unauthenticated.

---

## 3. Security assessment of each exception

**#1 /health, #2 docs** — **OK.** No sensitive data; standard open probes. `/openapi.json` discloses the full route schema (informational only).
**#3 register/login** — **OK in intent, weak in config.** Public bootstrap is correct, but `min_length=6` password and no rate limiting; must not be publicly abused.
**#4 /v1/auth/me** — **OK with caveat.** Works, but `X-API-Key` is accepted without validation and any non-empty key yields 404 (no user matches). Not exploitable for data, but the dual-key/JWT conflation is a design smell.
**#5 /chat, /status** — **WEAKENS.** `/chat` is a plain POST into `get_core().process()` — an **unauthenticated tool-execution entry point** reachable from the network. `/status` probes upstream service health (information disclosure).
**#6 /ws/live, /v1/live** — **WEAKENS.** WebSockets are not subject to HTTP middleware at all. `/v1/live` streams colony snapshots + synthetic heartbeats; `/ws/live` accepts arbitrary JSON that drives voice (`voice_text`, `voice_switch`, `voice_interrupt`) and broadcasts system events. An unauthenticated client can command the voice pipeline, inject events, and DoS the queue.
**#7 conditional `/v1/` + `/static/` exemption** — **WEAKENS.** This is the dominant exception: it makes the **entire protected surface optional**. When the env var is unset, authentication is effectively disabled for all of `/v1/*`. Combined with the default bind of `0.0.0.0:8000`, a deployed instance with no configured key is fully open.
**#7 side effect on register/login** — **WEAKENS / deadlocks.** Because the blanket `/v1/` gate runs *before* the auth routes, when `ELARA_API_KEY` **is** set, `/v1/auth/register` and `/v1/auth/login` also require an `X-API-Key`. No way to obtain that key exists → **account creation is blocked whenever the service key is configured**. This defeats the purpose of registration and is the reverse of the intended exempt list.

---

## 4. Empirical verification (TestClient, no `ELARA_API_KEY` in environment)

```
GET /health                          -> 200
GET /v1/cells                        -> 200   (auth silently bypassed)
GET /v1/cells/{id}                   -> 200
POST /chat                           -> 422   (endpoint exists, no auth gate)
```
Result: with the key unset, a protected route returns HTTP 200. Confirms the fail-open behavior of the conditional exemption.

---

## 5. Root causes

1. Middleware exempts `/v1/*` by **prefix** and gates it on an **environment variable** instead of failing closed.
2. Public auth bootstrap (`register`, `login`) is **not carved out** from the `/v1/` gate — the blanket prefix covers it.
3. WebSockets are registered outside the middleware layer entirely (Starlette ships `WebSocket` as a separate route type).
4. `/chat` and `/status` are normal `@app` routes, outside the `/v1/` prefix and thus outside the gate.
5. Dual auth (API key + JWT) with an unvalidated `X-API-Key` fallback in `get_current_user`.

---

## 6. How to make the exceptions fail-safe

1. **Fail closed.** The service gate must require `X-API-Key` for every `/v1/*` and `/static/*` path **unconditionally** (never `if _API_KEY`). If no key is configured, refuse to start when bound to a non-loopback interface.
2. **Carve out the bootstrap.** Exempt only the exact paths `/v1/auth/register`, `/v1/auth/login`, `/v1/auth/me` (and `/health`, `/docs`, `/openapi.json`, `/redoc`) with an explicit allowlist, so no other `/v1/` route is covered by the gate.
3. **One auth mechanism.** Use JWT for all `/v1/*` endpoints; drop the `X-API-Key`-as-token fallback in `get_current_user`. Keep API keys scoped to a dedicated service prefix (e.g., `/v1/service/*`) if they remain.
4. **Authenticate WebSockets.** Require a bearer token in the query string (`?token=`) and validate on connect; reject `voice_text`/`voice_switch`/`voice_interrupt` from unauthenticated sockets.
5. **Authenticate /chat.** Place it under the same gate as `/v1/*` (or add a dedicated auth dependency).
6. **Rate-limit** `/v1/auth/*` (login/register) against brute force.
7. **Audit test the exception list.** Add a regression test that starts the app with no env vars and asserts: `/health` and `/docs` pass; every other route returns 401; register still works; `/chat` returns 401.
8. **Document the whitelist** in the repo (this list) so new endpoints are checked against it before merging.

---

## 7. Acceptance criteria

- **AC-1** — With `ELARA_API_KEY` unset, only `/health`, `/docs`, `/openapi.json`, `/redoc`, and `/v1/auth/*` are reachable; every other `/v1/*` route returns `401`.
- **AC-2** — `/chat` and `/status` return `401` with no key configured.
- **AC-3** — WebSockets `/ws/live` and `/v1/live` refuse connections without authentication.
- **AC-4** — With `ELARA_API_KEY` set, `/v1/auth/register` and `/v1/auth/login` still work (key not required for bootstrap).
- **AC-5** — Every new endpoint added must be annotated as `public` or `auth_required`; no `/v1/*` route may depend on the presence of an env var for enforcement.
- **AC-6** — The exception list in this review is kept in sync with `server.py`; any change to the whitelist requires a documented security review.

**Bottom line:** The intended exceptions (/health, docs, auth bootstrap, /auth/me) do not weaken security. The *conditional* `/v1/*` exemption, the always-open WebSockets, and the unauthenticated `/chat` **do weaken security** and must be made fail-closed.
