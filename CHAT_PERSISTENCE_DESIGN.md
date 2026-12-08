# Authenticated Chat Persistence Design

**Status:** Implementation specification  
**Date:** 2026-12-08  
**Target branch:** `main`

## 1. Problem and scope

The active browser endpoint is `POST /chat` in `src/elara/api/server.py`. It authenticates the request and selects a per-account Core using the JWT subject, but it does not persist browser transcripts or pass prior turns to `ElaraCore.process()`. The UI keeps messages in a JavaScript array and currently initializes its session identifier as the literal `default`.

The generic `SessionStore` is not wired into this request path. Do not attach owner IDs to that unrelated subsystem as a shortcut.

This design introduces a dedicated authenticated conversation store. It covers browser conversations first. WhatsApp history is a separate integration and must not be silently merged into browser conversations.

## 2. Non-negotiable security invariants

1. The authenticated JWT subject is the sole source of `owner_id`. Never accept an owner ID from request JSON, query parameters, or UI state.
2. Every list, read, append, rename, and delete query must include both the resource ID and authenticated owner ID.
3. Conversation ownership is immutable after creation.
4. Unknown and other-user conversation IDs return the same not-found response; do not reveal whether another account owns an ID.
5. Conversation IDs are unpredictable UUIDs, but unguessability is not an authorization check.
6. Validate role values server-side. Clients cannot inject assistant/system messages into stored history.
7. Bound message size, history count, and total history characters/tokens before sending context to the model.
8. Database writes use parameterized SQL and transactions. Never build SQL from user-provided identifiers or content.
9. Persist under `get_data_dir()`, not the process working directory. Use restrictive file permissions where supported.
10. Do not log message bodies, provider secrets, access tokens, or recovery codes.

## 3. Storage model

Use a dedicated SQLite database at `get_data_dir() / "conversations.db"`.

### conversations

- `id TEXT PRIMARY KEY` — server-generated UUID.
- `owner_id TEXT NOT NULL` — internal JWT subject captured at creation.
- `title TEXT NOT NULL` — safe default derived from first user message, with length cap.
- `created_at TEXT NOT NULL` — UTC ISO-8601.
- `updated_at TEXT NOT NULL` — UTC ISO-8601.
- Index: `(owner_id, updated_at DESC)`.
- Foreign-key ownership is enforced by application queries; owner_id is never updated.

### conversation_messages

- `id INTEGER PRIMARY KEY AUTOINCREMENT`.
- `conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE`.
- `owner_id TEXT NOT NULL` — duplicated for efficient owner-scoped queries and checked against parent ownership in the same transaction.
- `role TEXT NOT NULL CHECK(role IN ('user','assistant'))`.
- `content TEXT NOT NULL`.
- `created_at TEXT NOT NULL`.
- Index: `(conversation_id, id)` and `(owner_id, conversation_id, id)`.

Enable SQLite foreign keys on every connection. Use WAL mode if compatible with the app's backup strategy. Apply schema migrations transactionally and fail startup clearly if migration fails; never silently discard an existing database.

## 4. Authenticated API contract

All routes below require the existing browser/JWT authentication middleware.

- `GET /v1/conversations` — list only the caller's conversations, newest activity first; return IDs, titles, and timestamps, not message bodies.
- `POST /v1/conversations` — create an empty conversation; server generates ID and binds JWT subject.
- `GET /v1/conversations/{conversation_id}/messages` — return messages only after owner-scoped parent lookup.
- `DELETE /v1/conversations/{conversation_id}` — delete only the caller's conversation and its messages.
- `POST /chat` — accept an optional `conversation_id` in addition to message/task_type. If omitted, create a conversation for backward compatibility. Ignore/reject legacy `context` as a source of identity or history; never treat it as trusted transcript data.

A missing or foreign conversation must return the same 404 response. All successful responses should include the conversation ID so the browser can retain it.

## 5. Chat turn lifecycle

1. Authenticate and derive owner ID from verified claims.
2. Resolve the conversation using `WHERE id = ? AND owner_id = ?`; create one if the request omitted an ID.
3. Load only the most recent bounded messages for that conversation and owner.
4. Save the new user message before calling the provider, so a process crash does not erase the user's submitted turn.
5. Pass the bounded prior history to `ElaraCore.process(..., conversation_history=...)`. The Core signature accepts `list[tuple[str, str]]`; the implementation should pass ordered `(role, content)` pairs and verify the context builder's role mapping in tests.
6. Save the assistant response after successful generation, then update `updated_at`.
7. On provider failure, return an explicit non-success HTTP status. Do not return an ordinary 200 response containing an error string. Preserve the saved user message and make the failed turn visible/retryable without duplicating it.
8. Use a request/turn idempotency key before adding automatic retries. Do not claim exactly-once delivery without implementing and testing it.

## 6. Browser integration

Replace the in-memory-only chat lifecycle with API-backed state:

- On authenticated chat panel load, call `GET /v1/conversations`.
- Create a conversation through the API rather than using the literal `default`.
- On selection, fetch that conversation's messages.
- Send `conversation_id` with each chat turn.
- Reconcile the returned persisted user/assistant messages into the UI.
- After refresh or reconnect, reload from the server.
- Keep optimistic rendering clearly marked pending; roll it back or mark failed on API errors.
- Never store transcript content or owner identity in localStorage as an authorization mechanism.

## 7. WhatsApp boundary

WhatsApp currently keeps per-account/per-chat runtime histories in memory. Browser persistence must not accidentally change WhatsApp behavior. A later WhatsApp persistence milestone should use a channel-scoped conversation key and retain account ownership, chat identity, and Google-verification entitlement checks. Do not expose WhatsApp conversations in browser lists unless an explicit product decision and authorization design permit it.

## 8. Required tests before release

### Store tests
- Create/list/read/append/delete for owner A.
- Owner B cannot list, read, append to, rename, or delete A's conversation.
- A foreign and nonexistent ID have indistinguishable 404 behavior at the API boundary.
- Ownership cannot be changed by update operations.
- Restart/reopen the store and verify conversation and messages survive.
- Foreign-key cascade works; malformed roles and oversized messages are rejected.
- Concurrent writes do not corrupt ordering or ownership.

### API tests
- Missing/invalid auth is rejected.
- Request-supplied owner IDs cannot override JWT subject.
- Every operation is owner-scoped.
- Provider history contains only the selected conversation's bounded prior turns.
- Provider errors do not return a false successful response.
- Omitted conversation ID creates a new server-owned conversation.
- Foreign conversation ID cannot be used to cause a model call or write.

### Browser acceptance
- Send multiple turns, refresh, and verify history restores.
- Create two conversations and switch between them.
- Sign in as a second family member and verify no first-user conversation is visible or accessible.
- Reconnect after server restart and verify history remains.
- Test on desktop and Android browser.

## 9. Release gate

Do not mark family chat history or conversation isolation complete until store tests, API cross-account tests, restart tests, and browser refresh/switching acceptance tests pass. CI green for unrelated suites is not evidence for this feature.
