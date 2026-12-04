# Guardian Human Approval Channel Contract

Status: design contract; implementation must remain fail-closed until every requirement below is enforced and tested.

Related work: Issue #7 (Guardian-backed, separately authenticated human approvals).

## Security objective

A controlled tool action may execute only after an authorized human explicitly approves the exact immutable action that ELARA is about to execute. Authentication of an ELARA client, possession of the shared Guardian IPC token, being on the home LAN, or sending a text response such as `yes` is not human approval.

## Trust boundaries

1. **ELARA client IPC** authenticates an ELARA process to Guardian. Its shared token is not an approver credential and must never mint approvals.
2. **Approval client** is a separately enrolled approver device or local approval frontend. It authenticates with its own per-approver key, independent of the ELARA client token.
3. **Guardian** owns pending challenges, validates approver authorization and action binding, records the decision, and atomically consumes a grant.
4. **ToolDecisionRunner** is the enforcement point. It must request authorization immediately before execution and must pass the exact approved arguments to the executor.
5. **Android over LAN** is an untrusted transport. LAN presence, mDNS discovery, IP address, and Wi-Fi membership are never authorization.

## Immutable action identity

Every approval challenge must bind all of these fields:

- authenticated ELARA user ID;
- authenticated conversation/session ID;
- tool name and tool version (when versioned);
- canonical strict-JSON arguments, including every argument;
- SHA-256 digest of the canonical identity payload;
- unique, unpredictable action/request ID;
- creation time, expiry, and one-time nonce.

Canonicalization must reject non-string object keys, unsupported values, NaN, and Infinity. The executor must receive the same immutable argument snapshot used to compute the digest. Any mutation, identity change, expiry, or digest mismatch invalidates the request.

## Approval protocol

1. Runner creates a pending action with a short expiry (maximum 5 minutes) and submits its identity to Guardian.
2. Guardian returns a non-authorizing challenge identifier. Merely creating or reading a challenge does not approve it.
3. An enrolled approval client authenticates using its own per-device signing key and retrieves the human-readable action summary plus the complete action identity/digest.
4. The approval UI must clearly show the requesting user, tool, target, and material arguments. Truncated summaries must not replace the full digest-bound action. Dangerous or opaque arguments must be expandable before approval.
5. The human explicitly chooses approve or deny. The approval client signs a domain-separated payload containing challenge ID, action digest, decision, approver ID, nonce, and expiry.
6. Guardian verifies the signature, enrollment status, authorization policy, nonce, expiry, and exact action digest. It stores an immutable decision and audit event.
7. Immediately before execution, Runner asks Guardian to consume the decision for the same user, session, tool, and digest. Guardian performs atomic single-use consumption. A replay, concurrent second consume, stale challenge, denial, missing Guardian, or mismatch is denied.
8. Runner executes only the exact immutable argument snapshot that was approved. It must not reconstruct or re-parse a different command from display text.

## Enrollment and credential handling

- Enrollment requires an explicit local administrative action and a short-lived pairing ceremony.
- Each approver has a distinct identity and key; revocation is immediate.
- Never reuse `ELARA_GUARDIAN_TOKEN`, the Guardian client token file, an ELARA session cookie, or a LAN discovery secret as an approver key.
- Prefer OS-protected key storage. Where the platform cannot protect a key adequately, require an explicit user-unlocked secret and document the residual risk.
- Do not log private keys, pairing secrets, session cookies, raw credentials, or sensitive tool arguments.
- Multiple family users must have separate approver identities and authorization scopes. Admin status alone must not expose private chats or grant blanket approval authority.

## Local CLI and Android requirements

- A local CLI may provide the first approval frontend, but a TTY prompt alone is not a cryptographic identity boundary. It must use an enrolled approver credential and explicit confirmation.
- Android pairing must authenticate the server and device, establish an encrypted authenticated channel, and use a per-device approver key. Same-Wi-Fi discovery is only discovery, never trust.
- Android must display the action details and require an explicit foreground confirmation. Background notifications, auto-approval, and plain chat text cannot grant permission.
- Reconnection, duplicate delivery, and app restarts must not turn a one-time challenge into a reusable grant.

## Required denial behavior

Fail closed on Guardian unavailability, malformed messages, unknown/revoked approvers, invalid signatures, missing fields, wrong user/session, digest mismatch, expiry, replay, concurrent consumption, unsupported platform security, or audit-write failure. Never fall back to the legacy ApprovalManager's plain text response for controlled actions.

## Required tests before enabling execution

- forged client IPC and shared-token-only approval attempts;
- approver signature, enrollment, revocation, and wrong-approver cases;
- challenge nonce, domain separation, expiry, and replay;
- user/session/tool/argument mutation and canonicalization edge cases;
- altered display summary versus full action digest;
- exact argument snapshot delivered to executor;
- simultaneous consume attempts (exactly one succeeds);
- Guardian crash, timeout, audit failure, and restart behavior;
- Android wrong-server, wrong-device, LAN attacker, duplicate packet, and reconnect cases;
- multi-user isolation and cross-user approval attempts;
- end-to-end tests proving no controlled tool executes without a valid separately authenticated human approval.

## Release gate

Do not enable Guardian-controlled tool execution, mark Issue #7 complete, or merge an implementation until the complete protocol is implemented, the end-to-end tests pass on supported platforms, and a security review confirms that the approval credential is independent from ordinary ELARA client authentication.
