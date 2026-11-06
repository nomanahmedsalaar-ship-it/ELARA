# ELARA Changelog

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