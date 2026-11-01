# ELARA × Hermes Agent Tools: Integration Audit & Implementation Plan

**Date:** 2026-10-30  
**Scope:** Read-only audit of `C:/ELARA/elara/src/elara/`  
**Goal:** Map Hermes Agent tools to ELARA architecture, classify portability, and produce an actionable implementation plan.

---

## 1. ELARA Tool System Architecture

### 1.1 Core Abstractions

| File | Role |
|---|---|
| `tools/base.py` | `Tool` (abstract base), `ToolResult` (dataclass: `success`, `output`, `error`) |
| `tools/schema.py` | `ToolSchema`, `ToolParameter` — declares name/desc/required/type and validates arguments |
| `tools/registry.py` | `ToolRegistry` — name→Tool dict with `register`, `get`, `list` |
| `tools/catalog.py` | `ToolCatalog` — serializes registry into JSON-friendly tool descriptions for the LLM |
| `tools/protocol.py` | `ToolProtocol` — system prompt fragment instructing the LLM to emit JSON `{"action":"tool", ...}` or `{"action":"response", ...}` |
| `tools/executor.py` | `ToolExecutor` — looks up tool, validates schema, checks `ToolSafetyPolicy`, executes, catches exceptions |
| `tools/safety_policy.py` | `ToolSafetyPolicy` — categorizes tools into `READ_ONLY_TOOLS`, `CONTROLLED_WRITE_TOOLS`, `RESTRICTED_TOOLS`; enforces approval gates |
| `tools/approval_manager.py` | `ApprovalManager` — creates, expires, and checks single-use approval requests with audit trail |
| `tools/approval.py` | `ToolApproval` — execution-time token carrying an `ApprovalDecision` |
| `tools/executor.py` | Entry point for all tool execution |
| `tools/decision.py` | `ToolDecision` — parsed LLM output (action, tool_name, arguments, message) |
| `tools/decision_parser.py` | `ToolDecisionParser` — JSON parser from brain response to `ToolDecision` |
| `tools/decision_adapter.py` | `ToolDecisionAdapter` — adapter wrapping parser |
| `tools/decision_runner.py` | `ToolDecisionRunner` — validates decision, triggers approval flow, executes |
| `tools/decision_service.py` | `ToolDecisionService` — orchestrates parse+run |
| `brain/tool_loop.py` | `ToolCallingLoop` — iterative loop: brain → parse decision → execute → feed result back to brain (max iterations) |

### 1.2 Integration Points

- **`core/core.py`** assembles the system:
  - Creates default `ToolRegistry` with 9 tools
  - Wraps it in `ToolCatalog`, `ToolProtocol`, `ToolExecutor`
  - Connects `ExecutionBridge` (execution layer) to `ToolExecutor`
  - Connects `ToolCallingLoop` to `BrainProvider` (or `AIProviderRouter`) and `ToolDecisionService`
  - `ElaraCore.execute_tool(name, args)` is the public API
  - `ElaraCore.process(message)` does: memory check → tool loop → response

- **Execution layer** (`execution/`):
  - `ExecutionBridge` converts `ExecutionStep` → tool call, with optional approval
  - `ExecutionService` runs plans, supports replanning
  - `ExecutableOrchestrator` walks plan steps and calls `ExecutionBridge`

- **Brain layer** (`brain/`):
  - `BrainProvider.generate(request)` → `BrainResponse`
  - Providers: `OllamaProvider`, `GeminiProvider`, `FreellmProvider`, `MagnitudeProvider`
  - `AIProviderRouter` dispatches by task type / default

- **Memory layer** (`memory/`):
  - `MemoryStore` (JSON file persistence)
  - `MemoryRetriever` (search)
  - `MemoryWriter`, `MemoryProfileService`
  - Intent detection for save/recall/query

- **Security model**:
  - Deterministic approval: controlled/restricted tools require a one-time approval token from `ApprovalManager`
  - No hard-coded approvals
  - `ToolSafetyPolicy` categorizes tools into read-only, controlled-write, restricted

---

## 2. Hermes Agent Tools Inventory

The task scope lists **27 tools** across core + deferred sets:

| # | Tool | Category | Portability |
|---|---|---|---|
| 1 | `terminal` | Terminal & Files | Directly ported (exists) |
| 2 | `read_file` | Terminal & Files | Directly ported (exists as `file_read`) |
| 3 | `write_file` | Terminal & Files | **Needs creation** |
| 4 | `patch` | Terminal & Files | **Needs creation** |
| 5 | `search_files` | Terminal & Files | Directly ported (exists as `file_search`) |
| 6 | `execute_code` | Agent orchestration | **Needs creation** |
| 7 | `web_search` | Web | **Needs creation** |
| 8 | `web_extract` | Web | **Needs creation** |
| 9 | `browser_exec` | Browser | Needs adaptation (ELARA has fragmented browser tools) |
| 10 | `vision_analyze` | Media | **Needs creation** |
| 11 | `text_to_speech` | Media | **Needs creation** |
| 12 | `memory` | Memory & recall | **Needs creation** (ELARA memory exists but not as a tool) |
| 13 | `delegate_task` | Agent orchestration | **Needs creation** |
| 14 | `skill_manage` | Skills | **Needs creation** |
| 15 | `skill_view` | Skills | **Needs creation** |
| 16 | `skills_list` | Skills | **Needs creation** |
| 17 | `manage_connections` | Integrations | **Needs creation** |
| 18 | `clarify` | Agent orchestration | **Needs creation** |
| 19 | `tool_search` | Core | **Needs creation** |
| 20 | `tool_describe` | Core | **Needs creation** |
| 21 | `tool_call` | Core | **Needs creation** |
| 22 | `browser_vault` | Browser (deferred) | **Needs creation** |
| 23 | `computer_use` | Computer use (deferred) | **Needs creation** |
| 24 | `cronjob_manage` | Automation (deferred) | **Needs creation** |
| 25 | `session_search` | Memory & recall (deferred) | **Needs creation** |
| 26 | `process_manage` | Terminal (deferred) | **Needs creation** |
| 27 | `todo_list` | Todo (deferred) | **Needs creation** |

---

## 3. Tool-by-Tool Gap Analysis

### 3.1 Already Ported / Directly Mapped

| Hermes Tool | ELARA Equivalent | Status |
|---|---|---|
| `terminal` | `TerminalTool` (`tools/terminal.py`) | ✅ Present. Windows/PowerShell focused; lacks Hermes multi-backend support (docker/ssh/singularity/modal/daytona/vercel_sandbox). |
| `read_file` | `FileReadTool` (`tools/file_read.py`) | ✅ Present. |
| `search_files` | `FileSearchTool` (`tools/file_search.py`) | ✅ Present. |

### 3.2 Needs Creation (New Files)

| Hermes Tool | Proposed ELARA File | Approach | Effort | Dependencies |
|---|---|---|---|---|
| `write_file` | `elara/tools/file_write.py` | New `FileWriteTool`. Extend `Tool`. Overwrite full file with validation. | S (2h) | None beyond stdlib |
| `patch` | `elara/tools/patch.py` | New `PatchTool`. Fuzzy find-replace. Hermes uses 9 strategies; ELARA can start with exact + whitespace-agnostic. | M (4h) | None |
| `execute_code` | `elara/tools/execute_code.py` | New `ExecuteCodeTool`. Run Python scripts with Hermes-style tool imports. Needs sandboxing. | L (8h) | subprocess, ast |
| `web_search` | `elara/tools/web_search.py` | New `WebSearchTool`. Wrap `web_search` backend (EXA, Tavily, etc.) or fallback to `curl`+search engine scraping. | M (4h) | `requests`, env vars for API keys |
| `web_extract` | `elara/tools/web_extract.py` | New `WebExtractTool`. Fetch URL, strip markup, truncate. Can reuse `web_search` HTTP layer. | S (3h) | `requests`, `html.parser` |
| `browser_exec` | `elara/tools/browser_exec.py` | New `BrowserExecTool`. Drive Playwright session. Hermes uses CDP + Python helpers. ELARA browser tools are stateless per call. | L (12h) | `playwright`, session state mgmt |
| `vision_analyze` | `elara/tools/vision_analyze.py` | New `VisionAnalyzeTool`. Call multimodal LLM (Gemini, GPT-4o, Ollama vision). | M (5h) | Vision-capable provider |
| `text_to_speech` | `elara/tools/text_to_speech.py` | New `TextToSpeechTool`. Call TTS provider (Edge TTS, OpenAI, ElevenLabs). Save to disk; return path. | M (5h) | `edge-tts` or API keys |
| `memory` | `elara/tools/memory.py` | New `MemoryTool`. Surface `save`, `search`, `recall` through tool interface instead of only intent detection. | S (2h) | None |
| `delegate_task` | `elara/tools/delegate_task.py` | New `DelegateTaskTool`. Spawn subagent via `AgentRuntime`. Return final summary. | L (8h) | `agents/runtime.py` |
| `skill_manage` | `elara/tools/skill_manage.py` | New `SkillManageTool`. CRUD for skills directory. | M (4h) | `pathlib`, yaml |
| `skill_view` | `elara/tools/skill_view.py` | New `SkillViewTool`. Read SKILL.md. | S (2h) | `pathlib` |
| `skills_list` | `elara/tools/skills_list.py` | New `SkillsListTool`. Scan skills dirs. | S (2h) | `pathlib` |
| `manage_connections` | `elara/tools/manage_connections.py` | New `ManageConnectionsTool`. Surface for OAuth/MCP connections. | L (8h) | MCP/OAuth plumbing |
| `clarify` | `elara/tools/clarify.py` | New `ClarifyTool`. Ask user questions, wait for response, return structured result. | M (6h) | Chat interface hooks |
| `tool_search` | `elara/tools/tool_search.py` | New `ToolSearchTool`. Search tool names/descriptions. | S (2h) | None |
| `tool_describe` | `elara/tools/tool_describe.py` | New `ToolDescribeTool`. Return JSON schema for a tool. | S (1h) | None |
| `tool_call` | `elara/tools/tool_call.py` | New `ToolCallTool`. Explicit tool invocation inside tool arguments (meta-tool). | M (4h) | `ToolExecutor` |
| `browser_vault` | `elara/tools/browser_vault.py` | New `BrowserVaultTool`. Autofill logins from encrypted store. | M (6h) | keyring / encrypted file |
| `computer_use` | `elara/tools/computer_use.py` | New `ComputerUseTool`. Desktop GUI via `cua-driver` or PyAutoGUI. | L (10h) | `cua-driver` / `pyautogui` |
| `cronjob_manage` | `elara/tools/cronjob_manage.py` | New `CronjobManageTool`. CRUD for scheduled jobs. | M (5h) | `tasks/` scheduler |
| `session_search` | `elara/tools/session_search.py` | New `SessionSearchTool`. FTS5 search over session DB. | L (8h) | SQLite session store (needs new subsystem) |
| `process_manage` | `elara/tools/process_manage.py` | New `ProcessManageTool`. Background process lifecycle. | M (6h) | `subprocess.Popen`, threading |
| `todo_list` | `elara/tools/todo_list.py` | New `TodoListTool`. In-memory task tree. | S (3h) | None |

### 3.3 Needs Adaptation

| Hermes Tool | ELARA Equivalent | Gap | Adaptation Plan | Effort |
|---|---|---|---|---|
| `terminal` | `TerminalTool` | Hermes supports docker/ssh/singularity/modal/daytona/vercel_sandbox backends, PTY, background processes, sudo, redaction, multi-shell persistence. ELARA only has PowerShell with allow-list. | Add `TerminalBackend` abstraction (local, docker, ssh). Add `TerminalCommandPolicy` plugin point. Add background process tracking. | L (10h) |
| `browser_exec` | Fragmented browser tools | Hermes offers a single `browser_exec` tool with persistent session state, CDP access, and many helpers. ELARA has 5 separate browser tools with no shared browser instance. | Consolidate into `BrowserSession` + `BrowserExecTool`. Maintain page state across calls. Add `session` parameter for isolation. | L (12h) |

### 3.4 Infeasible Without External Infrastructure

| Hermes Tool | Reason | Mitigation |
|---|---|---|
| `manage_connections` | Requires Nous Portal / OAuth gateway / MCP catalog infrastructure. ELARA is standalone. | Build stub with local MCP server management; full connector marketplace out of scope. |
| `session_search` | Requires persistent conversation DB with FTS5. ELARA has no session DB. | Implement minimal session recorder (SQLite) or mark as Phase 2. |
| `vision_analyze` / `text_to_speech` | Require external API keys or plugins. | Gate on provider capability; register only when configured. |
| `computer_use` | Requires `cua-driver` binary on `$PATH`. Windows support may vary. | Stub tool that checks for binary and returns helpful error; full implementation depends on driver maturity. |

---

## 4. Implementation Strategy

### 4.1 Phase 1 — Foundation & Parity (Sprint 1-2)

**Goal:** Port all file/terminal/web tools so ELARA can match Hermes basic functionality.

**Files to create:**
- `elara/tools/file_write.py` — `FileWriteTool`
- `elara/tools/patch.py` — `PatchTool`
- `elara/tools/web_search.py` — `WebSearchTool`
- `elara/tools/web_extract.py` — `WebExtractTool`

**Files to adapt:**
- `elara/tools/terminal.py` — Add backend abstraction + background process registry
- `elara/tools/terminal_policy.py` — Make allow-list configurable per backend

**Files to refactor:**
- `elara/tools/__init__.py` — Add new imports and `__all__`
- `elara/tools/safety_policy.py` — Register new tools in appropriate categories

**Testing:**
- `tests/test_file_write.py`
- `tests/test_patch.py`
- `tests/test_web_tools.py`
- `tests/test_terminal_backends.py`

**Effort:** ~20h total.

### 4.2 Phase 2 — Browser & Media (Sprint 3-4)

**Goal:** Unified browser automation and multimodal support.

**Files to create:**
- `elara/tools/browser_exec.py` — `BrowserExecTool` with session persistence
- `elara/tools/vision_analyze.py` — `VisionAnalyzeTool`
- `elara/tools/text_to_speech.py` — `TextToSpeechTool`
- `elara/tools/browser_vault.py` — `BrowserVaultTool` (stub first)

**Files to adapt:**
- Remove or deprecate individual `browser_*` tools in favor of unified `browser_exec`.

**Effort:** ~30h total.

### 4.3 Phase 3 — Agent Orchestration & Meta-Tools (Sprint 5-6)

**Goal:** Self-improvement, delegation, and meta-cognition.

**Files to create:**
- `elara/tools/execute_code.py` — `ExecuteCodeTool` (sandboxed Python runner)
- `elara/tools/delegate_task.py` — `DelegateTaskTool`
- `elara/tools/tool_search.py` — `ToolSearchTool`
- `elara/tools/tool_describe.py` — `ToolDescribeTool`
- `elara/tools/tool_call.py` — `ToolCallTool`
- `elara/tools/clarify.py` — `ClarifyTool`
- `elara/tools/memory.py` — `MemoryTool`

**Effort:** ~35h total.

### 4.4 Phase 4 — Skills & Automation (Sprint 7-8)

**Goal:** Procedural memory and scheduled tasks.

**Files to create:**
- `elara/tools/skill_manage.py` — `SkillManageTool`
- `elara/tools/skill_view.py` — `SkillViewTool`
- `elara/tools/skills_list.py` — `SkillsListTool`
- `elara/tools/cronjob_manage.py` — `CronjobManageTool`
- `elara/tools/todo_list.py` — `TodoListTool`
- `elara/tools/process_manage.py` — `ProcessManageTool`

**Files to adapt:**
- `elara/tasks/` — Expose scheduler to tool layer.

**Effort:** ~25h total.

### 4.5 Phase 5 — Advanced Integration (Sprint 9+)

**Goal:** Session history, connections, desktop control.

**Files to create:**
- `elara/tools/session_search.py` — `SessionSearchTool`
- `elara/tools/manage_connections.py` — `ManageConnectionsTool`
- `elara/tools/computer_use.py` — `ComputerUseTool`

**Effort:** ~25h total.

---

## 5. Recommended Code Structure

```
elara/tools/
  __init__.py
  base.py                    # Tool, ToolResult
  schema.py                  # ToolSchema, ToolParameter
  registry.py                # ToolRegistry
  catalog.py                 # ToolCatalog
  protocol.py                # ToolProtocol
  executor.py                # ToolExecutor
  safety_policy.py           # ToolSafetyPolicy (extend categories)
  approval.py                # ToolApproval
  approval_manager.py        # ApprovalManager
  approval_policy.py         # ApprovalPolicy
  approval_request.py        # ApprovalRequest
  decision.py                # ToolDecision
  decision_parser.py         # ToolDecisionParser
  decision_adapter.py        # ToolDecisionAdapter
  decision_runner.py         # ToolDecisionRunner
  decision_service.py        # ToolDecisionService
  decision_validator.py      # ToolDecisionValidator

  terminal.py                # TerminalTool (refactor for backends)
  terminal_policy.py         # TerminalCommandPolicy (make configurable)

  file_read.py               # Existing
  file_write.py              # New
  file_edit.py               # Existing
  file_list.py               # Existing
  file_search.py             # Existing
  file_info.py               # Existing
  file_delete.py             # Existing
  file_move.py               # Existing
  patch.py                   # New

  web_search.py              # New
  web_extract.py             # New

  browser_exec.py            # New (unified)
  browser_navigate.py        # Existing (deprecate)
  browser_click.py           # Existing (deprecate)
  browser_type.py            # Existing (deprecate)
  browser_screenshot.py      # Existing (deprecate)
  browser_extract.py         # Existing (deprecate)
  browser_vault.py           # New

  vision_analyze.py          # New
  text_to_speech.py          # New

  memory.py                  # New
  session_search.py          # New

  execute_code.py            # New
  delegate_task.py           # New
  clarify.py                 # New

  skill_manage.py            # New
  skill_view.py              # New
  skills_list.py             # New

  manage_connections.py      # New
  computer_use.py            # New
  cronjob_manage.py          # New
  process_manage.py          # New
  todo_list.py               # New

  tool_search.py             # New
  tool_describe.py           # New
  tool_call.py               # New
```

---

## 6. Dependencies & Configuration

### 6.1 New Python Dependencies

| Package | Needed For | Install Command |
|---|---|---|
| `playwright` | `browser_exec`, browser vault | `pip install playwright && playwright install` |
| `requests` | `web_search`, `web_extract` | `pip install requests` |
| `beautifulsoup4` | `web_extract` | `pip install beautifulsoup4` |
| `edge-tts` or `gTTS` | `text_to_speech` | `pip install edge-tts` |
| `Pillow` | `vision_analyze` | `pip install Pillow` |
| `pyautogui` or `cua-driver` | `computer_use` | `pip install pyautogui` |
| `cryptography` | `browser_vault` | `pip install cryptography` |
| `croniter` | `cronjob_manage` | `pip install croniter` |

### 6.2 Environment Variables

Add to `config/settings.py`:

```python
# Web & browser
web_search_backend: str = ""  # exa, tavily, perplexity
web_search_api_key: str = ""
web_extract_backend: str = ""
web_extract_api_key: str = ""

# Browser
playwright_headless: bool = True
browser_session_dir: str = "data/browser_sessions"

# Media
tts_provider: str = "edge"  # edge, openai, elevenlabs
tts_api_key: str = ""
vision_provider: str = ""  # gemini, openai, ollama

# Skills
skills_dir: str = "~/.elara/skills"

# Terminal
terminal_backend: str = "powershell"  # powershell, docker, ssh
terminal_workdir: str = "."
terminal_timeout: int = 30

# Sessions
session_db_path: str = "data/sessions.db"
```

---

## 7. Effort Summary

| Phase | Focus | New Tools | Effort |
|---|---|---|---|
| 1 | Foundation & Parity | 5 | ~20h |
| 2 | Browser & Media | 5 | ~30h |
| 3 | Agent Orchestration | 7 | ~35h |
| 4 | Skills & Automation | 6 | ~25h |
| 5 | Advanced Integration | 3 | ~25h |
| **Total** | | **27** | **~135h** |

---

## 8. Risks & Open Questions

1. **Terminal backend diversity:** ELARA was built around PowerShell on Windows. Hermes supports Linux containers, SSH, cloud sandboxes. Migrating ELARA to be OS-agnostic is non-trivial.
2. **Browser session state:** Hermes `browser_exec` maintains state across calls via CDP. ELARA browser tools are stateless. Re-architecting to share a Playwright browser instance requires lifecycle management.
3. **Approval model compatibility:** Hermes has different security boundaries (approval prompts, vault). ELARA's deterministic `ApprovalManager` is stricter. Mapping Hermes tools to ELARA's approval gates requires careful policy design.
4. **Memory model:** ELARA memory is intent-triggered (save/recall/query). Hermes `memory` tool is explicit. Need to unify without breaking existing intent detection.
5. **Skills system:** ELARA has no skill concept. This is a full subsystem, not just tools.
6. **Session search:** ELARA has no conversation persistence layer. Building one is Phase 5 scope.
7. **No code changes were made** — this is a read-only audit. All file paths and structures above are proposals.

---

## 9. Deliverables

- [x] Inspected ELARA architecture (`C:/ELARA/elara/src/elara/`)
- [x] Identified tool system location (`src/elara/tools/`)
- [x] Mapped each Hermes tool to ELARA
- [x] Classified portability: directly ported / needs creation / needs adaptation / infeasible
- [x] Created implementation plan with file paths, structure, dependencies
- [x] Estimated effort per tool (~135h total)

---

*Report saved to `C:/ELARA/elara/HERMES_TOOL_INTEGRATION_PLAN.md` (this file).*
