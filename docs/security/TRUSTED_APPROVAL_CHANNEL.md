# Trusted Human Approval Channel — Security Contract

Status: design contract; implementation is not complete.

## Problem

The Guardian daemon's ordinary HMAC client token authenticates a local ELARA process. It does not prove that a human saw and approved a specific action. The shared-token `provide_approval` RPC was therefore disabled by PR #3. The current `ToolDecisionRunner` still uses the in-process `ApprovalManager`; it is not yet wired to Guardian.

## Non-negotiable security properties

1. **Separate authority:** ordinary client credentials may request an approval and inspect its status, but must never create, grant, or elevate an approval.
2. **Human-originated decision:** approval must arrive through a separately authenticated interactive channel controlled by the local user (not a tool call or an agent-supplied boolean).
3. **Exact binding:** the Guardian stores and validates the canonical tool name, exact normalized arguments or command digest, session ID, user ID, request ID, and expiry. Any mismatch denies execution.
4. **Single use:** approval is atomically consumed by the Guardian before execution authorization is returned. Replays and concurrent second use are denied.
5. **Fail closed:** unavailable daemon, failed authentication, malformed response, timeout, expired request, or missing approval blocks the action. No fallback to local `ApprovalManager` for Guardian-governed tools.
6. **No confused deputy:** the executor may execute only the exact action represented by the consumed Guardian decision; callers cannot substitute arguments after approval.
7. **Auditable lifecycle:** create, present, approve/deny, expire, consume, and reject events carry a correlation ID and safe metadata. Secrets and raw credentials are never logged.

## Intended request lifecycle

1. `ToolDecisionRunner` validates the proposed tool call and asks Guardian to create a pending request. This operation is authenticated as a normal client and cannot approve anything.
2. The trusted local approval UI/CLI obtains the pending request from Guardian and displays the exact action, target, session, and expiry to the user.
3. The user explicitly approves or denies through a distinct local-user authentication mechanism. Guardian verifies that mechanism; the ordinary daemon token is insufficient.
4. Guardian records the decision and returns a short-lived, single-use authorization bound to the exact request.
5. Immediately before execution, the executor asks Guardian to consume/validate that authorization against the exact tool name and arguments. Only a positive response permits execution.
6. Every error path denies execution. There is no in-process approval fallback.

## Implementation gates

- [ ] Define and threat-model the separate local-user authentication mechanism for Linux, Windows, and macOS.
- [ ] Add Guardian RPCs for request creation/status that are explicitly non-authorizing.
- [ ] Add a separately authenticated user-decision endpoint; reject ordinary HMAC clients.
- [ ] Add atomic, single-use consume/authorize RPC bound to exact arguments and identity.
- [ ] Add a Guardian client adapter and inject it into `ToolDecisionRunner`.
- [ ] Make Guardian mandatory for all controlled/restricted tools in production mode.
- [ ] Add integration tests proving normal clients cannot approve, changed arguments fail, replay fails, and daemon outage blocks execution.
- [ ] Run the full relevant CI matrix before calling this complete.

## Current safe behavior

Until all gates pass, sensitive actions must remain blocked when a trusted Guardian decision is unavailable. This document is a design checkpoint, not evidence that the approval channel or end-to-end enforcement has shipped.
