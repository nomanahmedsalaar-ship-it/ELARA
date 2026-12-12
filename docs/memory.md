# ELARA Memory Guide

This guide describes the current implementation. The memory layers do not all have the same persistence guarantees.

## Memory layers

| Layer | Current behavior | Persistence |
|---|---|---|
| Working | Short-lived conversation context | In memory; lost on process restart |
| Episodic | Event records | In memory in the current `LayeredMemory` implementation |
| Semantic | Searchable knowledge and embeddings | In memory in the current `LayeredMemory` implementation |
| User-approved | Explicitly approved profile memories | Stored through `MemoryStore` in `data/memories.json` |
| Consent | Per-layer consent state | Stored in `data/consent.json` |

Do not assume that working, episodic, or semantic entries survive a restart. Persistent storage for those layers is not yet implemented by `LayeredMemory`.

## Account isolation and storage paths

Authenticated memory API requests resolve the account from the verified JWT subject. ELARA normalizes that account ID, hashes it with SHA-256, and uses a separate workspace:

```text
<ELARA_DATA_DIR>/
  users/
    <sha256-of-normalized-account-id>/
      data/
        memories.json
        consent.json
```

The account ID or email address is not used directly as a directory name. Each authenticated account receives its own `LayeredMemory` instance and workspace. Do not copy one account's files into another account's workspace.

The root data directory is selected by `get_data_dir()`:

- If `ELARA_DATA_DIR` is set, that directory is used.
- Windows: `%LOCALAPPDATA%\\ELARA` (or the `APPDATA` fallback).
- macOS: `~/Library/Application Support/ELARA`.
- Linux: `$XDG_DATA_HOME/elara`, or `~/.local/share/elara` when unset.

Authenticated user cores and the memory-management API share the same account-scoped store at `users/<sha256-of-normalized-account-id>/data/memories.json`. This ensures memories saved by the assistant are the same records users can inspect and manage through the authenticated memory API. Standalone, non-account `ElaraCore` instances use the configured `ElaraSettings.memory_path` (which may be overridden with `ELARA_MEMORY_PATH`).

## Consent

Persistent memory writes should follow the relevant layer's consent state. The current `LayeredMemory` implementation stores consent in the account workspace's `data/consent.json`. Working memory is treated as in-context state; episodic, semantic, and user-approved writes check their respective consent settings.

If a consent file cannot be read, the current implementation falls back to default consent values. Review this behavior before treating consent storage as tamper-resistant or suitable for compliance-sensitive deployments.

## Legacy data and migration

Older installations may contain a shared `data/memories.json` file or data under an older `~/.elara/` location. A shared legacy file does not reliably identify which family member owns each entry.

**Do not automatically copy shared legacy memory into every account workspace.** That could disclose one person's private information to other household members. A future migration must require a verified owner/adoption decision, preserve the source, and avoid overwriting existing destination data.

Account-specific legacy workspaces may only be migrated after confirming that the old account identifier and hashing scheme match the current authenticated identity mapping. Until then, preserve the original data and do not guess ownership.

## Python usage

`LayeredMemory` can be instantiated with an explicit workspace:

```python
from elara.memory import LayeredMemory

memory = LayeredMemory(workspace_path="/path/to/account-workspace")
```

The default workspace argument is the current working directory. Production authenticated API code supplies the account-specific workspace explicitly; standalone callers should do the same if they need predictable storage.

## User-controlled deletion

Authenticated users can send `DELETE /v1/memory` to clear all personal memory in their own account workspace. The response reports how many entries were cleared from working, episodic, semantic, and user-approved memory.

This operation does not delete tasks, conversation history, provider configuration, or memory-consent preferences. It does not affect another account. The endpoint derives the account only from the verified JWT subject; it does not accept an account ID from the request body or query string.

## Current limitations

- Working, episodic, and semantic layers are currently process-memory structures, not durable stores.
- The persistent `MemoryStore` and consent file are account-workspace scoped when used through the authenticated memory API.
- The core `ELARA_MEMORY_PATH` setting is separate from authenticated per-account workspace storage.
- Backup and restore must preserve account ownership and must never merge one member's private memory into another member's data.
- Legacy shared memory needs an explicit, auditable ownership-adoption flow before migration.
