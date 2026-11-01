# ELARA Target Independent Architecture
**Version:** 1.0.0  
**Status:** Specification  
**Scope:** Target state; no implementation

---

## 1. Module Boundaries

### 1.1 Module Map

| Module | Responsibility | Owns | Depends on |
|--------|----------------|------|------------|
| **AgentCore** | Agent definition, lifecycle, capability scoring | `Agent`, `AgentRegistry`, `AgentRuntime`, `AgentContext` | ToolRuntime, ExecutionLifecycle |
| **ToolRuntime** | Tool registration, schema, execution, approval | `Tool`, `ToolRegistry`, `ToolCatalog`, `ToolExecutor`, `ToolDecisionService`, `ApprovalManager` | SecurityEngine |
| **MemoryEngine** | Layered memory: working, episodic, semantic, profile | `MemoryStore`, `MemoryRetriever`, `MemoryWriter`, `MemoryProfileService`, intent detectors | Storage adapters |
| **VoiceEngine** | STT/TTS, wake-word, voice session management | `VoiceSession`, `Transcriber`, `Synthesizer` | ModelRouter, Audio backends |
| **VisionEngine** | Image/video understanding, OCR, visual grounding | `VisionAnalyzer`, `ImageIngestor` | ModelRouter, multimodal providers |
| **BrowserEngine** | Browser automation, persistent sessions, vault | `BrowserSession`, `BrowserExec`, `BrowserVault` | ToolRuntime, SecurityEngine |
| **ComputerEngine** | Desktop control, shell, file system, process mgmt | `ShellExecutor`, `FileSystem`, `ProcessManager`, `ComputerUse` | ToolRuntime, SecurityEngine |
| **MultiAgentOrchestrator** | Goal decomposition, agent selection, coordination | `AgentOrchestrator`, `GoalPlanner`, `CellOrchestrator` | AgentCore, ExecutionLifecycle |
| **SkillsEngine** | Procedural memory: discover, load, run skills | `Skill`, `SkillRegistry`, `SkillManager` | ToolRuntime, MemoryEngine |
| **AutomationEngine** | Scheduled tasks, cron, triggers, durable execution | `Task`, `TaskStore`, `TaskWorker`, `Scheduler`, `Checkpoint` | ExecutionLifecycle, Storage adapters |
| **ConnectionManager** | Provider auth, MCP/OAuth connectors, vault | `Connection`, `CredentialVault`, `OAuthProvider`, `MCPClient` | SecurityEngine |
| **SessionManager** | Conversation persistence, search, summarization | `Session`, `SessionStore`, `SessionSearch` | MemoryEngine, Storage adapters |
| **TaskManager** | Execution planning, bridging, verification, replanning | `ExecutionGoal`, `ExecutionPlan`, `ExecutionBridge`, `ExecutionService`, `Planner` | ToolRuntime, MultiAgentOrchestrator |
| **ModelRouter** | Provider abstraction, routing, fallback | `AIProviderRouter`, `BrainProvider`, `ModelProfile` | ConnectionManager |
| **SecurityEngine** | Approval policies, safety categories, sandboxing | `ToolSafetyPolicy`, `ApprovalPolicy`, `Sandbox`, `CredentialVault` | — |
| **InstallationManager** | Bootstrap, hardware detection, dependency install | `BootstrapManager`, `Installer`, `EnvironmentProbe` | — |

### 1.2 Boundary Rules

1. **No cross-module dataclass imports** unless the type lives in a shared `contracts/` package.
2. **Communication only through interfaces** defined in Section 3.
3. **Storage adapters** are internal to each module; no module reads another module’s store file directly.
4. **SecurityEngine is the only module** that may define approval/safety policies; others consume them.

---

## 2. Execution Lifecycle

```
Message
  │
  ▼
SessionManager.new_session() / resume_session()
  │
  ▼
MemoryEngine.retrieve_context(session)
  │
  ▼
TaskRouter.route(message) → ExecutionGoal | direct_chat
  │
  ├─ direct_chat ──► ModelRouter.generate() ──► Response
  │
  ▼ (goal exists)
MultiAgentOrchestrator.decompose(goal) → ExecutionPlan
  │
  ▼
TaskManager.execute(plan)
  │
  ├─ ExecutionPlanner.plan() → steps
  ├─ ExecutableOrchestrator.walk(steps)
  │     │
  │     ├─ ExecutionBridge.invoke(step)
  │     │     ├─ SecurityEngine.check(step.tool_name)
  │     │     ├─ ApprovalManager.require(step)
  │     │     └─ ToolExecutor.execute(step) → ToolResult
  │     │
  │     └─ on failure: ReplanningService.replan()
  │
  ▼
ExecutionResult
  │
  ▼
MemoryEngine.write(result) [optional]
  │
  ▼
ModelRouter.generate(final_response) ──► Response
```

### 2.1 States

- **Message received** → SessionManager attaches or creates session.
- **Routing** → TaskRouter classifies: chat vs goal. Goals go to orchestrator.
- **Planning** → Brain or static planner produces `ExecutionPlan` with ordered `ExecutionStep`s.
- **Execution** → Each step is a tool call. Pending approvals pause execution.
- **Response** → Final aggregated result is generated and returned. Session updated.

---

## 3. Integration Interfaces

All interfaces are structural: a module must implement these methods to participate. No module imports another module’s internals.

### 3.1 AgentCore Contract

```python
class IAgentRegistry:
    def register(agent: Agent) -> None: ...
    def get(name: str) -> Agent | None: ...
    def list() -> list[Agent]: ...

class IAgentRuntime:
    def start() -> None: ...
    def heartbeat(message: str) -> None: ...
    def complete(message: str) -> None: ...
    def fail(message: str) -> None: ...
    @property
    def status(self) -> AgentStatus: ...

class IAgent:
    @property
    def name(self) -> str: ...
    @property
    def capabilities(self) -> tuple[str, ...]: ...
    def capability_score(goal: ExecutionGoal) -> int: ...
    def can_handle(goal: ExecutionGoal) -> bool: ...
```

### 3.2 ToolRuntime Contract

```python
class ITool:
    @property
    def name(self) -> str: ...
    @property
    def schema(self) -> ToolSchema: ...
    def execute(**kwargs) -> ToolResult: ...

class IToolRegistry:
    def register(tool: ITool) -> None: ...
    def get(name: str) -> ITool | None: ...
    def list() -> list[ITool]: ...

class IToolExecutor:
    def execute(tool_name: str, arguments: dict) -> ToolResult: ...

class IApprovalManager:
    def create_request(tool_name: str) -> ApprovalRequest: ...
    def provide_approval(request_id: str, decision: ApprovalDecision) -> None: ...
    def is_approved(request_id: str) -> bool: ...
```

### 3.3 MemoryEngine Contract

```python
class IMemoryStore:
    def save(memory: Memory) -> None: ...
    def all() -> list[Memory]: ...
    def search(query: str) -> list[Memory]: ...
    def clear() -> None: ...

class IMemoryRetriever:
    def search(query: str) -> list[Memory]: ...
    def search_by_intent(intent: QueryIntent) -> list[Memory]: ...

class IMemoryWriter:
    def save(content: str, memory_type: str, category: str) -> None: ...
```

### 3.4 Execution Lifecycle Contract

```python
class IExecutionPlanner:
    def plan(goal: ExecutionGoal, context: AgentContext) -> ExecutionPlan: ...

class IExecutionService:
    def execute(plan: ExecutionPlan) -> ExecutionResult: ...

class IExecutionBridge:
    def invoke(step: ExecutionStep) -> ToolResult: ...
    def provide_approval(step_id: str, approved: bool) -> None: ...

class IReplanningService:
    def replan(failed_step: ExecutionStep, context: ExecutionContext) -> ExecutionPlan | None: ...
```

### 3.5 ModelRouter Contract

```python
class IBrainProvider:
    def generate(request: BrainRequest) -> BrainResponse: ...

class IModelRouter:
    def register(name: str, provider: IBrainProvider) -> None: ...
    def generate(request: BrainRequest, provider: str | None = None) -> BrainResponse: ...
    def providers(self) -> list[str]: ...
```

### 3.6 SecurityEngine Contract

```python
class IToolSafetyPolicy:
    def category(tool_name: str) -> ToolCategory: ...
    def requires_approval(tool_name: str) -> bool: ...

class ISandbox:
    def execute(command: str, cwd: str) -> ProcessResult: ...
    def cleanup() -> None: ...
```

---

## 4. Technical Risks

### 4.1 Windows Sandboxing

- **Risk:** `TerminalTool` and `ComputerEngine` execute arbitrary shell commands. On Windows, privilege escalation, PowerShell execution policy, and lack of native sandboxing are high-risk.
- **Mitigation:**
  - `ToolSafetyPolicy` categorizes tools into READ_ONLY, CONTROLLED_WRITE, RESTRICTED.
  - RESTRICTED tools always require approval.
  - Long-term: run restricted tools inside Windows Sandbox, Docker, or WSL2.
  - Execution policy enforced via `TerminalCommandPolicy` configurable allow-list.

### 4.2 Cross-Process Communication

- **Risk:** Background tasks, browser sessions, and voice pipelines need IPC. ELARA currently runs in-process; future scaling requires out-of-process workers.
- **Mitigation:**
  - Define module interfaces now; allow swap to gRPC/HTTP later.
  - Use FastAPI lifespan for in-process wiring; prepare for message queue abstraction.
  - Session and task stores already use file/SQLite; keep format stable.

### 4.3 Provider Auth

- **Risk:** API keys for Gemini, Ollama, Tavily, EXA, etc. must not leak to logs or tool arguments.
- **Mitigation:**
  - All secrets flow through `ConnectionManager` + `CredentialVault`.
  - Providers receive pre-resolved clients; tools never see raw keys.
  - Log redaction for provider URLs and credentials.

### 4.4 Session Persistence

- **Risk:** ELARA has no conversation history DB. Session state is in-memory only.
- **Mitigation:**
  - Introduce `SessionStore` with SQLite + FTS5 for search.
  - Session data: messages, tool calls, memory writes, approvals.
  - Retention policy: configurable TTL + manual purge.

### 4.5 Background Services

- **Risk:** TaskWorker, browser sessions, voice listener must survive API restarts.
- **Mitigation:**
  - Durable task model with `TaskStore` checkpointing.
  - Browser sessions serialized to disk after each action.
  - Windows service wrapper (`pywin32` or NSSM) for production.

### 4.6 Bio-Cell Drift

- **Risk:** Bio-cell colony is a parallel abstraction. Without stable contracts, it diverges from the target architecture.
- **Mitigation:**
  - `CellOrchestrator` implements `IAgentOrchestrator` interface.
  - Cells are tools + agents; `CellKind` maps to capability tuples.
  - Future work: retire redundant cell-specific modules in favor of unified `AgentCore` + `MultiAgentOrchestrator`.

---

## 5. Data Models

All models are frozen dataclasses unless noted. IDs are `str` (UUID). Timestamps are UTC `datetime`.

### 5.1 Session

```python
@dataclass(frozen=True)
class Session:
    id: str
    created_at: datetime
    updated_at: datetime
    user_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    status: SessionStatus = SessionStatus.ACTIVE
```

`SessionStatus`: ACTIVE, ARCHIVED, DELETED.

### 5.2 Task

```python
@dataclass
class Task:
    id: str
    goal: str
    status: TaskStatus = TaskStatus.PENDING
    priority: int = 0
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    result: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
```

`TaskStatus`: PENDING, RUNNING, WAITING_APPROVAL, COMPLETED, FAILED, CANCELLED.

### 5.3 Agent

```python
@dataclass(frozen=True)
class Agent:
    name: str
    role: str
    capabilities: tuple[str, ...] = ()
```

### 5.4 Tool

```python
@dataclass(frozen=True)
class ToolSchema:
    name: str
    description: str
    parameters: tuple[ToolParameter, ...] = ()

@dataclass(frozen=True)
class ToolParameter:
    name: str
    type: str
    description: str
    required: bool = False

@dataclass(frozen=True)
class ToolResult:
    success: bool
    output: str
    error: str | None = None
```

### 5.5 Skill

```python
@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    description: str
    path: Path
    enabled: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)
```

### 5.6 Memory

```python
@dataclass(frozen=True)
class Memory:
    id: str
    content: str
    memory_type: str = "long_term"
    category: str = "profile"
    created_at: datetime
    session_id: str | None = None
    tags: tuple[str, ...] = ()
```

### 5.7 Credential

```python
@dataclass(frozen=True)
class Credential:
    id: str
    service: str
    key: str  # encrypted at rest
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
```

---

## 6. Storage Model

### 6.1 Files

| Store | Format | Path |
|-------|--------|------|
| MemoryStore | JSONL | `data/memories.jsonl` |
| TaskStore | SQLite | `data/tasks.db` |
| SessionStore | SQLite + FTS5 | `data/sessions.db` |
| SkillStore | Filesystem | `~/.elara/skills/` |
| CredentialVault | Encrypted JSON | `data/vault.enc` |
| BrowserSessions | JSON | `data/browser_sessions/` |

### 6.2 SQLite Schema (sessions.db)

```sql
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    user_id TEXT,
    metadata TEXT,
    status TEXT NOT NULL DEFAULT 'active'
);
CREATE VIRTUAL TABLE sessions_fts USING fts5(
    content=sessions, content_rowid=rowid, id, metadata
);
CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata TEXT,
    FOREIGN KEY (session_id) REFERENCES sessions(id)
);
```

---

## 7. Migration Principles

1. **No legacy code is reused** per project policy. Bio-cell modules are temporary scaffolding until unified under AgentCore + TaskManager.
2. **Interfaces before implementations.** Define contracts in `contracts/`, implement adapters in each module.
3. **Feature flags.** New modules introduced behind flags; old paths deprecated but not removed until replacement is stable.
4. **Test contracts independently.** Each module has its own test suite validating only its interface.

---

## 8. Open Questions

- Should `SessionManager` own `SessionSearch`, or should `MemoryEngine` subsume it?
- Should `BrowserEngine` reuse `ComputerEngine`’s shell session, or remain isolated?
- Should `SkillsEngine` be user-extensible (file-based) or also allow network-loaded skills?
- What is the canonical representation of a “multi-modal message”: text + image + audio attachments in a single `Message` model?

---

*End of specification.*
