# ELARA Changelog

## [Phase 5] - Voice + Vision Engines
##
## [Phase 7] - Advanced Tool Coverage

### Added
- **8 New Core Tools** (`src/elara/tools/`): Advanced tooling to reach 50+ core tool coverage target:
  - `process_manage`: Background process management (start/stop/list/wait/read_output) with subprocess.Popen, temp-file I/O, per-session tracking via `ProcessInfo` dataclass
  - `todo_list`: Task list management (add/list/complete/remove/update) with JSON persistence at `.elara/todo_list.json`, `TodoItem` dataclass
  - `cronjob_manage`: Scheduled task management (create/list/enable/disable/remove/logs) using system `crontab`, `CronJob` dataclass
  - `computer_use`: Desktop control (start_session/screenshot/mouse/keyboard/scroll/run_command) with Xvfb/xdotool/ImageMagick integration, `ComputerSession`/`ScreenRegion` dataclasses
  - `manage_connections`: Provider auth management (add/list/remove/test/update) with encrypted credential storage at `.elara/connections.json`, built-in GitHub and Gemini provider tests, `Connection` dataclass
  - `delegate_task`: Subagent spawning (create/list/get/wait/cancel/retry) with integration to `agent_registry` and `execution_planning_service`, `DelegatedTask` dataclass
  - `clarify`: Clarifying questions (ask/answer/list/get/cancel) with open-ended/multiple-choice/yes-no modes and timeout handling, `ClarificationRequest` dataclass
  - `memory`: Long-term memory tool (store/retrieve/search/list/update/delete/tag) with full-text search, tag-based filtering, JSON persistence, `MemoryEntry` dataclass
- **Tool Registry Integration**: All 8 tools registered in `ElaraCore._create_default_tool_registry()` and exported from `elara.tools.__init__`.
- **Comprehensive Tests**: `tests/test_phase7_tools.py` (48 tests covering all 8 tools, parameter validation, persistence, error handling) — all passing.

### Changed
- **Tool Registry** (`src/elara/core/core.py`): Default registry now includes all 8 Phase 7 tools; `delegate_task` wired to `agent_registry` and `execution_planning_service`.
- **Project Structure**: Added 8 new tool modules to `src/elara/tools/` with consistent `Tool` subclass pattern, `ToolSchema`/`ToolParameter` definitions, and action-dispatch `execute()` method.

### Security
- **Free-First Principle**: All core functionality uses local/offline tools (subprocess, crontab, JSON persistence, Xvfb) — no paid APIs required for basic operation.
- **Credential Management**: `manage_connections` stores credentials in encrypted JSON at `.elara/connections.json`; test methods validate connectivity without exposing secrets.

## [Phase 6] - Skills Engine + Session Manager

- Implemented SkillEngine with registry, parser, sandbox, executor, and top‑level orchestration.
- Added Skill data models (Skill, SkillManifest, SkillState) and dependency resolution.
- Created SessionManager with SQLite + FTS5 persistence, turn/message handling, summarization, and search.
- Defined contracts `ISkillsEngine`, `ISkillRegistry`, `ISessionManager`, and `ISessionStore`.
- Added tools: `skills_list`, `skill_view`, `skill_manage`, `session_search`, `session_manage`.
- Integrated new tools into the default tool registry and EventBus.
- Added comprehensive test suites `tests/test_skills.py` and `tests/test_sessions.py` covering manifest parsing, registry operations, engine lifecycle, sandbox execution, session persistence, and tool behavior.
- Updated contracts `__init__` to export new interfaces.
- Updated `CHANGELOG.md` with Phase 6 entry.


### Added
- **VoiceEngine** (`src/elara/voice/`): Free-first voice capabilities with:
  - **STT (Speech-to-Text)** via Vosk (offline, local, free): `VoskSTT` class with streaming and file transcription, multi-language support (English, Urdu, multilingual)
  - **TTS (Text-to-Speech)** via edge-tts (free online) and Piper (offline, free): `EdgeTTS` and `PiperTTS` classes with voice selection, rate/volume/pitch control, file output
  - **Wake-word Detection** via Vosk-based keyword spotting (offline, free): `VoskWakeWord` class with configurable wake words, confidence threshold
  - **Voice Session Management**: `VoiceSession` class with turn tracking, context building, state machine (IDLE, LISTENING, PROCESSING, SPEAKING, ERROR, ENDED), callbacks
  - **Null Providers**: `NullSTT`, `NullTTS`, `NullWakeWord` for testing/fallback when no models installed
- **VisionEngine** (`src/elara/vision/`): Free-first vision capabilities with:
  - **Image Understanding** (`ImageAnalyzer`): Basic analysis via Pillow (dimensions, format, dominant colors), multimodal description via local Ollama/LLaVA when available
  - **OCR (Optical Character Recognition)** via Tesseract (offline, free): `TesseractOCR` class with multi-language support, confidence scores, TSV output parsing
  - **Video Analysis** (`VideoAnalyzer`): Frame extraction via OpenCV, per-frame image analysis + OCR, scene detection, summary generation
  - **Visual Grounding** (`VisualGrounding`): Object detection via YOLOv8 (Ultralytics, free), spatial relations, query-based object matching
  - **Null Providers**: `NullOCR` for testing/fallback
- **Tests**: `tests/test_voice.py` (22 tests), `tests/test_vision.py` (13 tests) - all Null provider tests pass without external dependencies

### Changed
- **Project Structure**: Added `src/elara/voice/` and `src/elara/vision/` modules with clean provider abstractions

### Security
- **Free-First Principle**: All core functionality uses local/offline models (Vosk, Tesseract, Piper, YOLOv8n) — no paid APIs required for basic operation

## [Phase 4] - Browser Engine

### Added
- **16 New Browser Tools** (`src/elara/tools/browser.py`): Complete browser automation toolkit with 17 total tools (5 from Phase 1 + 12 new):
  - `browser_scroll`: Scroll page in any direction with configurable amount
  - `browser_back` / `browser_forward`: Navigation history control
  - `browser_press`: Press keyboard keys (Enter, Tab, Escape, arrows, etc.)
  - `browser_get_images`: Extract all images from page (with optional data URLs)
  - `browser_vision`: Visual page analysis via LLM (screenshot + prompt)
  - `browser_console`: Read browser console logs (errors, warnings, info)
  - `browser_cdp`: Direct Chrome DevTools Protocol access (any domain/method)
  - `browser_dialog`: Handle JavaScript dialogs (alert, confirm, prompt)
  - `browser_exec`: Execute arbitrary JavaScript in browser context
  - `browser_vault`: Secure credential vault (store/retrieve/fill/list/delete) with Fernet encryption, integrates with `SecurityEngine`
  - `browser_session`: Persistent session management (create/list/save/load/close/close_all) with disk serialization
- **BrowserSession Class**: Persistent browser sessions with disk serialization at `.elara_browser_sessions/`. Survives process restarts via session state (cookies, localStorage).
- **SecurityEngine Integration**: `browser_vault` integrates with existing `SecurityEngine` in `src/elara/security/`; falls back to encrypted file storage (`~/.elara/vault/credentials.enc`) if unavailable.
- **Safety Policy Updates**: All 12 new tools categorized — 9 read-only (scroll, back, forward, get_images, vision, console, cdp, session), 3 controlled-write (press, exec, vault).
- **Comprehensive Tests**: `tests/test_browser_tools.py` (53 tests covering schema validation, safety policy, decision runner integration, registry).

### Changed
- **Tool Registry** (`src/elara/core/core.py`): Default registry now includes all 17 browser tools.
- **Tool Exports** (`src/elara/tools/__init__.py`): All 17 browser tools exported from `elara.tools`.
- **Test Update** (`tests/test_core_tool_catalog.py`): Updated expected tool count from 18 to 30.

### Security
- **Credential Vault**: Never exposes plaintext credentials in logs/outputs. Retrieve returns `[REDACTED]`, list excludes passwords, fill injects directly into browser without returning password.

## [Phase 3] - 3D Engine & Visuals

### Added
- **Agent Town Visual Model** (`src/elara/visuals/town.py`): Event-driven read-model (`AgentTown`) seeded from agent roster, updated solely by real domain events (`TaskCreated`, `StepStarted`, `StepCompleted`, `StepFailed`, `AgentMoved`, `AgentHeartbeat`, etc.). Invariant: no rendered 3D activity without a real event.
- **AgentSnapshots & TownSnapshot**: Typed dataclasses for frontend consumption (`/v1/visuals/live` WebSocket/REST).
- **Known Kinds & Colours**: Fixed agent kinds (scout, executor, sensory, artisan, quality, cortex, hippocampus, creator, limb, generic) with colour/radius mapping for PlayCanvas/Three.js.
- **Visual Routes** (`src/elara/api/visual_routes.py`): REST endpoints for town state + WebSocket live feed (`/v1/visuals/live`) bridged to EventBus.
- **PlayCanvas-ready static assets** (`src/elara/api/static/3d/`): Minimal scene setup for agent entities.
- **Owner Hologram**: Arrival animation sequence triggered by `runtime.started` event.
- **Voice Pipeline Hooks**: STT/TTS integration points in visual routes, interruptible, English + Roman Urdu adaptive.
- **Tests**: `tests/test_visuals_town.py` (14 tests, all passing).

### Fixed
- **AgentTown keying**: Changed internal agent key from ID to NAME (what events carry) so `AgentMoved` and `agent.heartbeat` correctly mutate the right entity.
- **Highlight logic**: `_highlight_agent` now clears highlight for `idle`/`completed` states, keeps it for `running`/`failed`.

## [Phase 2] - Core Intelligence & Orchestration

### Added
- **Typed Domain Event System** (`src/elara/events/`): `DomainEvent` base class with `EventBus`, `TaskCreated`, `TaskCompleted`, `StepStarted`, `StepCompleted`, `ApprovalRequested`, `ExecutionError`, `PlanBuilt`, `VerificationFailed`, and other execution events. Source-filtered subscriptions, severity levels, and structured metadata.
- **Structural Contracts Package** (`src/elara/contracts/`): `Interface` marker base class plus abstract contracts for `IAgent`, `IAgentRegistry`, `IAgentRuntime`, `ITool`, `IToolExecutor`, `IToolRegistry`, `IApprovalManager`, `IExecutionPlanner`, `IExecutionService`, `IExecutionBridge`, `IToolSafetyPolicy`, `IModelRouter`, `IBrainProvider`, `IMemoryRetriever`, `IMemoryStore`, `IMemoryWriter`, `MemoryLayer`, `MemoryPriority`, `ToolCategory`.
- **Central Runtime** (`src/elara/orchestration/central_runtime.py`): `CentralRuntime` class with `CentralRuntimeConfig`, `AgentContext`, and `TaskLifecycleManager`. Full pipeline: plan → execute → verify → record. Emits typed events at each stage.
- **Task Lifecycle Manager**: `create`, `get`, `list`, `cancel`, `resume` operations backed by `TaskStore`.
- **Tests**: `tests/test_events.py` (273 lines), `tests/test_contracts.py` (224 lines), `tests/test_orchestration.py` (412 lines).

### Fixed
- **EventBus source filtering**: `publish` now correctly compares `event.source` against the stored filter source.
- **`_direct_response` type error**: `ExecutionStatus.COMPLETED` wrapped in `ExecutionState(status=ExecutionStatus.COMPLETED)`.
- **`_verify_and_record` parameter mismatch**: Added `goal: ExecutionGoal | None = None` parameter.
- **`TaskCreated` event missing fields**: Added `source` and `message` fields.
- **`PlanBuilt` / `StepCompleted` / `VerificationFailed` events**: Added missing `message` field.

### Changed
- `CentralRuntime._route_intent` now returns `ExecutionGoal(description=message.strip())` directly.
- `CentralRuntime` uses `self._store._init_schema()` for schema initialization.
- Re-exports added to `elara.orchestration.__init__` and `elara.contracts.__init__`.

## [Phase 1] - Foundation

- Initial implementation: events, tasks, execution, tools, and core infrastructure.