# ELARA Master Architecture

**Version:** 1.0.0  
**Date:** 2026-10-30  
**Status:** Phase 0 deliverable — consolidated from audit materials  
**Source materials:**
- `docs/architecture/ELARA_TARGET_ARCHITECTURE.md` — target architecture spec
- `SECURITY_RELIABILITY_SPEC.md` — 27 security/reliability requirements
- `hermes_tool_inventory.md` — verified Hermes tool inventory (83 tools)
- `src/elara/` — 158 Python source files across 22 modules

---

## 1. Current Architecture (As-Built)

### 1.1 Module Inventory

ELARA currently has **158 Python source files** across these modules in `src/elara/`:

| Module | Files | Responsibility | Status |
|--------|-------|----------------|--------|
| `core/` | 2 | ElaraCore orchestrator, task routing | Working |
| `tools/` | 37 | ToolRegistry, ToolExecutor, ApprovalManager, decision pipeline, 15 tool implementations | Partial — 10 tools registered in default registry |
| `agents/` | 15 | AgentOrchestrator, AgentSignalBus, AgentHealthMonitor, ServerHealthMonitor, SupervisorAgent | Working |
| `execution/` | 18 | ExecutionService, ExecutionBridge, ExecutionPlanner, ReplanningService, BrainPlanner | Working |
| `memory/` | 13 | MemoryStore, MemoryRetriever, MemoryWriter, MemoryProfileService, working/episodic/semantic layers | Working |
| `bootstrap/` | 18 | BootstrapManager, BootstrapController, Recovery, DependencyAuditor, hardware detection | Working (recovery_count: 210 suggests bootstrap instability) |
| `providers/` | 6 | AIProviderRouter, GeminiProvider, OllamaProvider, MagnitudeProvider, FreeLLMProvider | Working |
| `brain/` | 4 | BrainProvider interface, ToolCallingLoop, ResponseNormalizer | Working |
| `api/` | 3 | FastAPI server, task routes, health/status endpoints | Working |
| `bio/` | 12 | Bio-Cell modules (scout, artisan, immune, hippocampus, etc.) | Parallel abstraction — planned retirement |
| `config/` | 2 | ElaraSettings (env vars) | Working |
| `log/` | 2 | Basic logging | Minimal |
| `identity/` | 2 | ElaraIdentity | Working |
| `personality/` | 2 | ElaraPersonality | Working |
| `state/` | 2 | StateManager (online/offline) | Working |
| `context/` | 2 | ContextEngine (request building) | Working |
| `events/` | 1 | Event infrastructure | Minimal |
| `security/` | 1 | Module exists, minimal content | Minimal |
| `devices/` | 1 | Module exists, minimal content | Minimal |

### 1.2 Current Tool Registry

`ElaraCore._create_default_tool_registry()` registers **10 tools**:

| # | Tool | File | Registered |
|---|------|------|------------|
| 1 | CalculatorTool | `tools/calculator.py` | ✅ |
| 2 | TerminalTool | `tools/terminal.py` | ✅ |
| 3 | FileReadTool | `tools/file_read.py` | ✅ |
| 4 | FileEditTool | `tools/file_edit.py` | ✅ |
| 5 | FileListTool | `tools/file_list.py` | ✅ |
| 6 | FileSearchTool | `tools/file_search.py` | ✅ |
| 7 | FileInfoTool | `tools/file_info.py` | ✅ |
| 8 | FileDeleteTool | `tools/file_delete.py` | ✅ |
| 9 | FileMoveTool | `tools/file_move.py` | ✅ |
| 10 | PatchTool | `tools/patch.py` | ✅ |

**Not registered despite being implemented:**

| Tool | File | Issue |
|------|------|-------|
| FileWriteTool | `tools/file_write.py` | Implemented but not in `_create_default_tool_registry()` |
| WebSearchTool | `tools/web_search.py` | Implemented but not in registry; `_DG_API` typo at line 64 (should be `_DDG_API`) |
| WebExtractTool | `tools/web_extract.py` | Implemented but not in registry |
| BrowserNavigateTool, BrowserClickTool, etc. | `tools/browser.py` | 5 browser tools implemented but not in registry |

**Not exported from `tools/__init__.py.__all__`:**

| Missing Export | File |
|----------------|------|
| `ApprovalManager` | `tools/approval_manager.py` |
| `TerminalPolicy` | `tools/terminal_policy.py` |
| `TerminalBackend` | `tools/terminal_backend.py` |
| `ToolSafetyPolicy` | `tools/safety_policy.py` |

### 1.3 Current Provider Stack

| Provider | Module | Config | External Dependency |
|----------|--------|--------|---------------------|
| Gemini | `providers/gemini.py` | `GEMINI_API_KEY` env var | google-genai SDK, HTTPS API |
| Ollama | `providers/ollama.py` | `ELARA_OLLAMA_URL` env var | Ollama service on :11434 |
| Magnitude | `providers/magnitude.py` | `ELARA_MAGNITUDE_URL` env var | Magnitude service on :11435 |
| FreeLLM | `providers/freellm.py` | `ELARA_FREE_LLM_API_KEY` env var | External API |

AIProviderRouter supports per-task-type routing and fallback chains.

### 1.4 Current Data Storage

| Store | Format | Path | Encryption |
|-------|--------|------|------------|
| Memory | JSON | `data/memories.json` | None |
| Tasks | SQLite WAL | `data/tasks.db` | None |
| Checkpoints | SQLite WAL | `data/checkpoints.db` | None |
| Bootstrap state | JSON | `data/bootstrap_state.json` | None |
| Credentials | Env vars | — | None |

### 1.5 Current API Surface

FastAPI server with WebSocket endpoint. Routes:
- `GET /health` — status check
- `GET /status` — provider connectivity + monitoring
- `GET /tasks/health` — pending/recoverable task counts
- `POST /tasks/{id}/approval` — approval decisions
- `POST /bootstrap/recover` — bootstrap recovery
- WebSocket — live chat with error reporting

---

## 2. Target Architecture (16 Modules)

Target from `ELARA_TARGET_ARCHITECTURE.md`:

| Module | Responsibility | Owns | Depends on |
|--------|----------------|------|------------|
| **AgentCore** | Agent definition, lifecycle, capability scoring | Agent, AgentRegistry, AgentRuntime, AgentContext | ToolRuntime, ExecutionLifecycle |
| **ToolRuntime** | Tool registration, schema, execution, approval | Tool, ToolRegistry, ToolCatalog, ToolExecutor, ToolDecisionService, ApprovalManager | SecurityEngine |
| **MemoryEngine** | Layered memory: working, episodic, semantic, profile | MemoryStore, MemoryRetriever, MemoryWriter, MemoryProfileService, intent detectors | Storage adapters |
| **VoiceEngine** | STT/TTS, wake-word, voice session management | VoiceSession, Transcriber, Synthesizer | ModelRouter, Audio backends |
| **VisionEngine** | Image/video understanding, OCR, visual grounding | VisionAnalyzer, ImageIngestor | ModelRouter, multimodal providers |
| **BrowserEngine** | Browser automation, persistent sessions, vault | BrowserSession, BrowserExec, BrowserVault | ToolRuntime, SecurityEngine |
| **ComputerEngine** | Desktop control, shell, file system, process mgmt | ShellExecutor, FileSystem, ProcessManager, ComputerUse | ToolRuntime, SecurityEngine |
| **MultiAgentOrchestrator** | Goal decomposition, agent selection, coordination | AgentOrchestrator, GoalPlanner, CellOrchestrator | AgentCore, ExecutionLifecycle |
| **SkillsEngine** | Procedural memory: discover, load, run skills | Skill, SkillRegistry, SkillManager | ToolRuntime, MemoryEngine |
| **AutomationEngine** | Scheduled tasks, cron, triggers, durable execution | Task, TaskStore, TaskWorker, Scheduler, Checkpoint | ExecutionLifecycle, Storage adapters |
| **ConnectionManager** | Provider auth, MCP/OAuth connectors, vault | Connection, CredentialVault, OAuthProvider, MCPClient | SecurityEngine |
| **SessionManager** | Conversation persistence, search, summarization | Session, SessionStore, SessionSearch | MemoryEngine, Storage adapters |
| **TaskManager** | Execution planning, bridging, verification, replanning | ExecutionGoal, ExecutionPlan, ExecutionBridge, ExecutionService, Planner | ToolRuntime, MultiAgentOrchestrator |
| **ModelRouter** | Provider abstraction, routing, fallback | AIProviderRouter, BrainProvider, ModelProfile | ConnectionManager |
| **SecurityEngine** | Approval policies, safety categories, sandboxing | ToolSafetyPolicy, ApprovalPolicy, Sandbox, CredentialVault | — |
| **InstallationManager** | Bootstrap, hardware detection, dependency install | BootstrapManager, Installer, EnvironmentProbe | — |

### 2.1 Current-to-Target Mapping

| Current Module | Target Module | Gap |
|----------------|---------------|-----|
| `agents/` | AgentCore + MultiAgentOrchestrator | Mostly aligned. Missing: capability scoring, formal contracts |
| `tools/` | ToolRuntime + SecurityEngine | 10 tools registered of 83 target; missing: approval export, terminal backends |
| `memory/` | MemoryEngine | Layered memory exists but no profile service depth, no consolidation |
| `execution/` | TaskManager | ExecutionService, Bridge, Planner exist. Missing: formal contracts |
| `providers/` + `brain/` | ModelRouter | Router exists. Missing: ConnectionManager for auth |
| `tasks/` | AutomationEngine | Scheduler, worker, checkpoint exist. Missing: durable task model |
| `api/` | SessionManager | API exists but no conversation persistence/search |
| `bootstrap/` | InstallationManager | Bootstrap works but unstable (recovery_count: 210) |
| `bio/` | — | Planned retirement, folded into AgentCore |
| — | VoiceEngine | **Not started** |
| — | VisionEngine | **Not started** |
| — | SkillsEngine | **Not started** |
| `tools/browser.py` | BrowserEngine | 5 tools implemented but not registered; no persistent sessions or vault |
| `security/` | SecurityEngine | Module exists but minimal |
| `log/` | SecurityEngine (audit) | Basic logging only; no structured audit |

---

## 3. Execution Lifecycle

```
Message
  │
  ▼
SessionManager.new_session() / resume_session()    [CURRENT: in-memory only]
  │
  ▼
MemoryEngine.retrieve_context(session)             [CURRENT: MemoryRetriever.search()]
  │
  ▼
TaskRouter.route(message) → ExecutionGoal | direct_chat    [CURRENT: works]
  │
  ├─ direct_chat ──► ModelRouter.generate() ──► Response   [CURRENT: works]
  │
  ▼ (goal exists)
MultiAgentOrchestrator.decompose(goal) → ExecutionPlan     [CURRENT: AgentOrchestrator]
  │
  ▼
TaskManager.execute(plan)                              [CURRENT: ExecutionService]
  │
  ├─ ExecutionPlanner.plan() → steps                   [CURRENT: BrainExecutionPlanner]
  ├─ ExecutableOrchestrator.walk(steps)                [CURRENT: works]
  │     │
  │     ├─ ExecutionBridge.invoke(step)                [CURRENT: works]
  │     │     ├─ SecurityEngine.check(step.tool_name)  [CURRENT: safety_policy.py]
  │     │     ├─ ApprovalManager.require(step)         [CURRENT: works]
  │     │     └─ ToolExecutor.execute(step) → ToolResult  [CURRENT: works]
  │     │
  │     └─ on failure: ReplanningService.replan()     [CURRENT: works]
  │
  ▼
ExecutionResult
  │
  ▼
MemoryEngine.write(result) [optional]                  [CURRENT: works]
  │
  ▼
ModelRouter.generate(final_response) ──► Response      [CURRENT: works]
```

---

## 4. Integration Interfaces

See `ELARA_TARGET_ARCHITECTURE.md` Section 3 for full interface contracts:
- **IAgentRegistry** / **IAgentRuntime** / **IAgent** — AgentCore
- **ITool** / **IToolRegistry** / **IToolExecutor** / **IApprovalManager** — ToolRuntime
- **IMemoryStore** / **IMemoryRetriever** / **IMemoryWriter** — MemoryEngine
- **IExecutionPlanner** / **IExecutionService** / **IExecutionBridge** / **IReplanningService** — TaskManager
- **IBrainProvider** / **IModelRouter** — ModelRouter
- **IToolSafetyPolicy** / **ISandbox** — SecurityEngine

Current state: Most of these classes exist but without formal contract interfaces in a shared `contracts/` package. Cross-module imports are direct rather than interface-based.

---

## 5. Data Flow

### 5.1 Request Flow
1. User sends message → FastAPI WebSocket or REST endpoint
2. ElaraCore.process() → TaskRouter.route() classifies as chat or goal
3. Chat path: MemoryRetriever → ContextEngine.build_request() → ProviderRouter.generate() → normalize_response() → return
4. Goal path: AgentOrchestrator → BrainExecutionPlanner → ExecutionService → step-by-step tool execution with approval gates → final response

### 5.2 Data Stores
```
User Message ──► MemoryStore (JSONL) ──► MemoryRetriever (search)
                      │
                      ▼
              TaskStore (SQLite WAL) ──► CheckpointStore (SQLite WAL)
                      │
                      ▼
              ApprovalManager (in-memory, 5min expiry)
                      │
                      ▼
              StateManager (online/offline state)
```

---

## 6. Gap Analysis

### 6.1 Critical Gaps

| Gap | Impact | Source |
|-----|--------|--------|
| FileWriteTool/WebSearchTool/WebExtractTool not in default registry | 3 tools invisible to the system | `core/core.py` line 295-307 |
| WebSearchTool `_DG_API` typo (line 64) | web_search tool crashes on use | `tools/web_search.py` |
| DockerBackend/SSHBackend are stubs | No sandboxed execution possible | `tools/terminal_backend.py` |
| TerminalPolicy/TerminalBackend not in `tools/__init__.py.__all__` | Cannot import from `elara.tools` | `tools/__init__.py` |
| No process sandboxing | Full user privileges on tool execution | `SECURITY_RELIABILITY_SPEC.md` S1 |
| No credential encryption | API keys in plaintext env vars | `SECURITY_RELIABILITY_SPEC.md` C1-C2 |
| No audit trail | No forensic capability | `SECURITY_RELIABILITY_SPEC.md` A1-A3 |
| No conversation persistence | Session state lost on restart | `ELARA_TARGET_ARCHITECTURE.md` §4.4 |
| Bootstrap recovery loop (count: 210) | Unstable startup | `SECURITY_RELIABILITY_SPEC.md` §4.3 |
| VoiceEngine/VisionEngine/SkillsEngine | No voice, vision, or skills | Target architecture |
| 73 of 83 Hermes tools not implemented | Massive capability gap | `hermes_tool_inventory.md` |

### 6.2 Security Summary (27 requirements, ~125h)

| Category | Count | Priority | Effort |
|----------|-------|----------|--------|
| Sandboxing (S1-S3) | 3 | High/Medium | 26h |
| Permissions (P1-P4) | 4 | High/Medium | 18h |
| Credentials (C1-C4) | 4 | High/Medium | 16h |
| Recovery (R1-R4) | 4 | High/Medium/Low | 11h |
| Audit (A1-A5) | 5 | High/Medium/Low | 15h |
| Monitoring (M1-M4) | 4 | Medium | 16h |
| Background (B1-B4) | 4 | High/Medium/Low | 22h |

### 6.3 Technical Risks

From `ELARA_TARGET_ARCHITECTURE.md` §4:
1. **Windows Sandboxing** — No native sandbox; restricted tools run with full user privileges
2. **Cross-Process Communication** — In-process only; future scaling needs out-of-process workers
3. **Provider Auth** — API keys in plaintext env vars
4. **Session Persistence** — In-memory only, no conversation history DB
5. **Background Services** — TaskWorker, browser sessions, voice must survive restarts
6. **Bio-Cell Drift** — Bio-cell colony diverges from target architecture

---

## 7. Migration Principles

From `ELARA_TARGET_ARCHITECTURE.md` §7:

1. **No legacy code is reused** per project policy. Bio-cell modules are temporary scaffolding.
2. **Interfaces before implementations.** Define contracts in `contracts/`, implement adapters in each module.
3. **Feature flags.** New modules behind flags; old paths deprecated but not removed until replacement is stable.
4. **Test contracts independently.** Each module has its own test suite validating only its interface.

---

*Consolidated from ELARA_TARGET_ARCHITECTURE.md, SECURITY_RELIABILITY_SPEC.md, hermes_tool_inventory.md, and `src/elara/` source audit.*
