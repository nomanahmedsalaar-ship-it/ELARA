# M2 Core Assistant — Integration Audit

**Audit date:** 2026-12-12  
**Audited branch:** `main`  
**Audited revision:** `953e4c1711f1e66afef797b6bad858a802aa4887`  
**Status:** Baseline audit; no runtime behavior changed.

## Existing foundations to preserve

| Area | Existing implementation | Assessment |
|---|---|---|
| Provider contract | `src/elara/brain/brain.py` — `BrainProvider.generate(BrainRequest) -> BrainResponse` | Stable synchronous contract; no streaming/cancellation contract yet. |
| Provider selection | `src/elara/providers/router.py` — default provider, task routing, fallback | Reuse this router; add streaming with explicit parity for selection and fallback semantics. |
| Provider adapters | `gemini.py`, `ollama.py`, `freellm.py`, `magnitude.py` | All currently implement complete-response generation. Ollama/FreeLLM/Magnitude use blocking `urllib`; Gemini uses `generate_content`. |
| Credential storage | `account_config.py` — `CredentialVault` backed central provider store | Preserve encrypted vault and admin-only management. Never expose secrets to normal users or logs. |
| User isolation | `CentralProviderConfigStore.create_user_core` | Provider config is centrally shared; each authenticated user gets a separate Core and user-specific memory path. |
| Core pipeline | `core.py` — memory retrieval, context, provider routing and response normalization | Streaming must not bypass the existing request/context/security pipeline. |
| Conversation persistence | `chat/repository.py` — owner-scoped SQLite conversations/messages | Existing ownership checks and history limit are important invariants. |
| API chat | `api/server.py` — authenticated synchronous `POST /chat` | Currently stores user message, runs full Core process, then stores assistant response. No ordinary text streaming/cancel endpoint. |
| Memory | `memory/memory.py` — durable JSON records | Persists content, memory type, category and timestamp; provenance/source and explicit per-user management need assessment/addition. |
| Onboarding | `api/onboarding_consolidated.py` | Existing wizard and onboarding APIs; provider setup/connectivity verification needs an end-to-end audit before changing flow. |

## Confirmed gaps for M2

1. **Provider streaming contract:** `BrainProvider` exposes only synchronous `generate`. No shared async iterator or cancellation token exists.
2. **Adapter streaming:** provider adapters request complete responses. Streaming must be implemented adapter-by-adapter with provider-specific parsing and deterministic cleanup.
3. **Router streaming:** existing task routing/fallback exists only for complete responses. A streaming router must define when fallback is still safe (before any output is emitted) and must not silently switch providers mid-response.
4. **HTTP chat streaming:** authenticated `POST /chat` returns one complete `ChatResponse`. The normal text-chat path has no client-disconnect cancellation contract.
5. **Turn persistence:** the current route persists the user turn before provider execution. Provider failure can leave an unanswered user turn; streaming work should define explicit completion/error status or otherwise avoid ambiguous history.
6. **Memory provenance and controls:** memory records have no source/provenance field. User-facing list, inspect, delete and clear controls need ownership enforcement and tests.
7. **Configuration lifecycle:** environment-backed frozen `ElaraSettings` exists, and encrypted provider settings exist, but a unified versioned configuration schema/migration layer is not yet evident.
8. **Onboarding verification:** existing onboarding routes/wizard exist, but a single tested path that saves credentials securely and verifies a real provider connection must be demonstrated.

## Recommended implementation order

### M2-A — Provider contract (test first)
- Define a typed chunk/event contract and cooperative cancellation semantics.
- Keep `generate` backward compatible for all existing providers and test doubles.
- Add router tests for task selection, explicit provider selection, pre-output fallback, provider errors, and cancellation.
- Implement adapters in small increments; never buffer the entire answer while claiming it is streaming.

### M2-B — Authenticated conversation streaming
- Add a streaming endpoint without breaking existing `POST /chat` clients.
- Reuse `get_current_user`, `get_user_core`, owner-scoped conversation storage, and the same Core request/context path.
- Define start/chunk/complete/error/cancel events and safe disconnect cleanup.
- Persist assistant output only under a clearly defined successful completion policy; do not leak cross-user conversation IDs or provider secrets.

### M2-C — Memory controls and provenance
- Extend memory records with backward-compatible optional provenance/source metadata.
- Add authenticated owner-scoped memory list/delete/clear operations and tests.
- Preserve existing JSON files through explicit migration/default handling.
- Test retrieval relevance and user isolation.

### M2-D — Configuration and onboarding
- Introduce a versioned, validated configuration schema with migration tests.
- Reuse encrypted provider vault storage; do not duplicate plaintext configuration.
- Add provider connectivity verification that does not disclose keys and has bounded timeouts.
- Prove the first-run path end-to-end.

## Non-negotiable invariants

- All implementation remains on `main`, in small commits.
- Existing full pytest suite must remain green after each coherent change.
- Provider secrets remain encrypted and admin-managed in Central Server Mode.
- Authenticated user conversations and memories remain isolated.
- Streaming must not bypass ELARA Core, Guardian/approval checks, or audit controls.
- No Hermes runtime, code, or integration is introduced as a requirement.
- M2 is not complete until the documented roadmap exit gate passes on a clean setup.

## Next engineering change

Start with tests for the provider streaming contract and router behavior. Do not add an API streaming route until the provider-level contract, cancellation behavior, and adapter compatibility are covered.
