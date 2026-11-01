# ELARA Migration Roadmap

**Version:** 1.0.0  
**Date:** 2026-10-30  
**Source materials:**
- `ELARA_TARGET_ARCHITECTURE.md` — 16-module target state
- `SECURITY_RELIABILITY_SPEC.md` — 27 security/reliability requirements (~125h)
- `hermes_tool_inventory.md` — 83 Hermes tools
- `ELARA_CAPABILITY_MATRIX.md` — capability status
- `src/elara/` — 158 source files

---

## Phase 0 — Foundation Audit (DONE)

**Status:** ✅ Complete  
**Effort:** 16h (completed)

### Deliverables
- [x] ELARA_MASTER_ARCHITECTURE.md — Current state + target architecture consolidation
- [x] ELARA_CAPABILITY_MATRIX.md — 83 Hermes tools mapped, 11 beyond-Hermes capabilities
- [x] ELARA_MIGRATION_ROADMAP.md — This document
- [x] ELARA_INSTALLER_ARCHITECTURE.md — Cross-platform installer spec
- [x] ELARA_DEPENDENCY_AUDIT.md — Python deps + per-tool external deps + OS requirements
- [x] ELARA_ACCEPTANCE_CRITERIA.md — Per-capability acceptance criteria + security test requirements

### Exit Criteria
- All 6 Phase 0 documents written and verified
- Every source file (158) accounted for in module inventory
- All 83 Hermes tools mapped to ELARA status
- All 27 security requirements catalogued with effort estimates

---

## Phase 1 — Core Fixes + Tool Registration (~16h)

**Prerequisites:** Phase 0 complete

### 1.1 Register Missing Tools (2h)
- [ ] Add FileWriteTool to `ElaraCore._create_default_tool_registry()`
- [ ] Add WebSearchTool to `ElaraCore._create_default_tool_registry()`
- [ ] Add WebExtractTool to `ElaraCore._create_default_tool_registry()`
- [ ] Add BrowserNavigateTool, BrowserClickTool, BrowserTypeTool, BrowserScreenshotTool, BrowserExtractTool to registry

### 1.2 Fix WebSearchTool Typo (1h)
- [ ] Fix `_DG_API` → `_DDG_API` in `tools/web_search.py` line 64

### 1.3 Export Missing Modules (1h)
- [ ] Add `ApprovalManager` to `tools/__init__.py` `__all__`
- [ ] Add `TerminalPolicy` to `tools/__init__.py` `__all__`
- [ ] Add `TerminalBackend` to `tools/__init__.py` `__all__`
- [ ] Add `ToolSafetyPolicy` to `tools/__init__.py` `__all__`

### 1.4 Complete Terminal Backends (10h) — Security S2
- [ ] Implement DockerBackend (`tools/terminal_backend.py`)
- [ ] Implement SSHBackend (`tools/terminal_backend.py`)
- [ ] Default to DockerBackend in production environments

### 1.5 Stabilize Bootstrap (2h) — Security C4
- [ ] Fix bootstrap recovery loop (recovery_count: 210)
- [ ] Add maximum retry limit to bootstrap
- [ ] Add corruption detection to bootstrap state

### Exit Criteria
- All 15 implemented tools registered and functional
- Terminal backends complete (Docker + SSH)
- Bootstrap no longer in failure loop
- All tools/tests pass (103+ existing tests)

---

## Phase 2 — Security Hardening (~65h)

**Prerequisites:** Phase 1 complete

### 2.1 Sandboxing (26h) — S1, S2, S3
- [ ] Windows Job Object for tool execution isolation (S1, 8h)
- [ ] Complete DockerBackend/SSHBackend — done in Phase 1 (S2, 0h remaining)
- [ ] Code execution sandbox with restrictedpython or WASM (S3, 8h)
- [ ] Implement `execute_code` tool with sandboxed Python execution (10h)

### 2.2 Credential Security (16h) — C1, C2, C3, C4
- [ ] OS Keyring integration via `keyring` module (C1, 4h)
- [ ] Encrypted config with `cryptography.fernet` (C2, 6h)
- [ ] Token rotation for OAuth-based providers (C3, 4h)
- [ ] Secure bootstrap with atomic writes, retry limit (C4, 2h)

### 2.3 Permissions & Approvals (18h) — P1, P2, P3, P4
- [ ] Approval escalation policy (P1, 4h)
- [ ] Session-bound approvals (P2, 4h)
- [ ] Role-based tool access: READER/EDITOR/ADMIN (P3, 8h)
- [ ] Environment-aware terminal policy (P4, 2h)

### 2.4 Audit Logging (15h) — A1, A2, A3, A4, A5
- [ ] Structured JSON audit log (A1, 4h)
- [ ] Approval decision persistence (A2, 4h)
- [ ] Tool call logging (A3, 4h)
- [ ] API request logging middleware (A4, 2h)
- [ ] Log rotation (A5, 1h)

### Exit Criteria
- All 27 security requirements from SECURITY_RELIABILITY_SPEC.md addressed
- Audit log captures every tool call, approval, and API request
- Credentials encrypted at rest
- Tool execution in sandboxed context

---

## Phase 3 — Recovery & Background Operations (~25h)

**Prerequisites:** Phase 2 complete

### 3.1 Recovery (11h) — R1, R2, R3, R4
- [ ] Persisted DuplicateActionGuard (R1, 4h)
- [ ] Graceful shutdown handler (SIGTERM/SIGINT) (R2, 4h)
- [ ] Atomic file writes for JSON stores (R3, 2h)
- [ ] Periodic WAL checkpoint (R4, 1h)

### 3.2 Background Operations (22h) — B1, B2, B3, B4
- [ ] Thread supervisor for TaskWorker/TaskScheduler (B1, 6h)
- [ ] Background health check (B2, 4h)
- [ ] Dead letter queue for exhausted retries (B3, 4h)
- [ ] Concurrent worker pool (B4, 8h)

### 3.3 Monitoring (16h) — M1, M2, M3, M4
- [ ] CPU/Memory monitoring via psutil (M1, 4h)
- [ ] API cost tracking (M2, 4h)
- [ ] Rate limiting middleware (M3, 4h)
- [ ] Circuit breaker for providers (M4, 4h)

### Exit Criteria
- System survives restarts without data loss or duplicate actions
- Background threads monitored and auto-restarted
- Resource usage tracked and rate-limited
- Provider failures handled gracefully with circuit breaker

---

## Phase 4 — Browser Engine (~30h)

**Prerequisites:** Phase 1 complete (parallel with Phase 2)

- [ ] Register existing 5 browser tools in default registry (1h)
- [ ] Implement browser_scroll, browser_back, browser_press (4h)
- [ ] Implement browser_get_images, browser_vision (6h)
- [ ] Implement browser_console, browser_cdp, browser_dialog (8h)
- [ ] Implement browser_exec (Python in browser) (6h)
- [ ] Implement browser_vault (credential vault) (5h)
- [ ] Persistent browser sessions with disk serialization (4h)

### Exit Criteria
- All 16 browser tools functional
- Browser sessions survive restarts
- Credential vault integrated with SecurityEngine

---

## Phase 5 — Voice + Vision Engines (~40h)

**Prerequisites:** Phase 2 complete

### 5.1 VoiceEngine (20h)
- [ ] STT pipeline integration (6h)
- [ ] TTS pipeline integration (6h)
- [ ] Wake-word detection (4h)
- [ ] Voice session management (4h)

### 5.2 VisionEngine (20h)
- [ ] Image understanding via multimodal providers (6h)
- [ ] OCR integration (4h)
- [ ] Video analysis (6h)
- [ ] Visual grounding (4h)

### Exit Criteria
- Voice input/output functional
- Image and video analysis via vision_analyze tool
- text_to_speech tool functional

---

## Phase 6 — Skills Engine + Session Manager (~35h)

**Prerequisites:** Phase 2 complete

### 6.1 SkillsEngine (20h)
- [ ] Skill registry and discovery (6h)
- [ ] SKILL.md parsing and execution (6h)
- [ ] User-extensible skill filesystem (4h)
- [ ] Network-loaded skills (4h)

### 6.2 SessionManager (15h)
- [ ] SessionStore with SQLite + FTS5 (6h)
- [ ] Conversation persistence and search (5h)
- [ ] Session summarization (4h)

### Exit Criteria
- skills_list, skill_view, skill_manage tools functional
- session_search tool functional
- Conversations persist across restarts

---

## Phase 7 — Advanced Tool Coverage (~50h)

**Prerequisites:** Phases 4-6 complete

- [ ] process_manage — background process management (6h)
- [ ] todo_list — task list management (4h)
- [ ] cronjob_manage — scheduled tasks (6h)
- [ ] computer_use — desktop control (10h)
- [ ] manage_connections — provider auth management (6h)
- [ ] delegate_task — subagent spawning (8h)
- [ ] clarify — clarifying questions (4h)
- [ ] memory — expose as tool (2h)
- [ ] kanban_* — 14 kanban tools (20h, optional, can be deferred)
- [ ] Non-core tools: discord, feishu, yuanbao, x_search, video_gen (10h each, optional)

### Exit Criteria
- Core tool coverage ≥ 50 of 83 Hermes tools
- All deferred tools accessible via tool_search/tool_call pattern

---

## Phase 8 — Polish + Deployment (~45h)

**Prerequisites:** All prior phases complete

### 8.1 Contract Interfaces (8h)
- [ ] Define shared `contracts/` package with all 6 interface sets
- [ ] Refactor modules to use interfaces instead of direct imports
- [ ] Remove bio-cell redundancy in favor of unified AgentCore

### 8.2 Installer Implementation (40h) — from INSTALLER_ARCHITECTURE_SPEC.md
- [ ] Windows install.ps1 (12-stage) (16h)
- [ ] Linux install.sh (10h)
- [ ] macOS install.sh (6h)
- [ ] CLI implementation (elara status, doctor, tools, config, update, rollback, repair, uninstall) (8h)

### Exit Criteria
- One-command install on Windows/Linux/macOS
- Update/repair/rollback/uninstall working
- All modules communicate through formal interfaces
- Bio-cell modules retired or adapted

---

## Effort Summary

| Phase | Description | Effort | Dependencies |
|-------|-------------|--------|-------------|
| 0 — Foundation Audit | Complete | 16h | — |
| 1 — Core Fixes | Tool registration, typo fix, terminal backends | 16h | Phase 0 |
| 2 — Security Hardening | 27 requirements, sandboxing, credentials, audit | 65h | Phase 1 |
| 3 — Recovery + Background | Durability, monitoring, background ops | 25h | Phase 2 |
| 4 — Browser Engine | All 16 browser tools | 30h | Phase 1 |
| 5 — Voice + Vision | STT/TTS, multimodal | 40h | Phase 2 |
| 6 — Skills + Sessions | Procedural memory, conversation persistence | 35h | Phase 2 |
| 7 — Advanced Tools | 50 of 83 Hermes tools | 50h | Phases 4-6 |
| 8 — Polish + Deploy | Contracts, installer, retirement | 45h | All prior |
| **Total** | | **322h** | |

### Parallel Opportunities
- Phase 4 (Browser) can start after Phase 1.1 (browser tool registration)
- Phase 6 (Skills + Sessions) can run parallel with Phase 5 (Voice + Vision)
- Phase 7 phases can overlap with Phase 8 preparation

---

## Dependency Graph

```
Phase 0 (done)
  └── Phase 1 (core fixes, tool registration)
        ├── Phase 2 (security hardening) ──┬── Phase 5 (voice + vision) ──┐
        ├── Phase 4 (browser engine)       └── Phase 6 (skills + sessions) ├─ Phase 7 (advanced tools) ── Phase 8 (polish + deploy)
        └── Phase 3 (recovery + background) ──────────────────────────────────┘
```

---

*Source: ELARA_TARGET_ARCHITECTURE.md, SECURITY_RELIABILITY_SPEC.md, hermes_tool_inventory.md, INSTALLER_ARCHITECTURE_SPEC.md*
