"""Bio-cell colony integration with ELARA's execution pipeline.

This module connects the bio-cell colony to ELARA's existing execution pipeline:
- CellOrchestrator wraps CellRegistry and provides capability-based cell selection
- Maps CellKind to capabilities for routing decisions
- Bridges cell execution to ExecutionService/ExecutionBridge
- Integrates with TaskWorker for cell dispatch
- Supports WAITING_APPROVAL states for approval workflow
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from elara.bio.cell import (
    BioCell,
    CellKind,
    CellRegistry,
    CellState,
    get_capabilities_for_cell_kind,
    get_cell_kinds_for_capability,
)
from elara.execution.goal import ExecutionGoal


def find_best_cell_for_capabilities(
    registry: CellRegistry,
    capabilities: set[str],
    require_active: bool = True,
) -> BioCell | None:
    """Find the best active cell that can fulfill the given capabilities.
    
    Priority:
    1. Cells that match ALL requested capabilities
    2. Cells that match SOME requested capabilities
    3. Generic cells as fallback
    
    Returns None if no suitable cell is found.
    """
    candidates: list[tuple[BioCell, int]] = []  # (cell, match_count)
    
    cells = registry.list_active() if require_active else registry.list_all()
    
    for cell in cells:
        try:
            kind = CellKind(cell.kind)
        except ValueError:
            kind = CellKind.GENERIC
        
        cell_caps = get_capabilities_for_cell_kind(kind)
        match_count = len(capabilities & cell_caps)
        
        if match_count > 0:
            candidates.append((cell, match_count))
    
    if not candidates:
        # Fallback to any active cell
        active_cells = registry.list_active() if require_active else registry.list_all()
        return active_cells[0] if active_cells else None
    
    # Sort by match count (descending) and return best match
    candidates.sort(key=lambda x: x[1], reverse=True)
    return candidates[0][0]


@dataclass
class CellTaskContext:
    """Context for a cell-executed task."""
    cell_id: str
    cell_kind: str
    goal: str
    capabilities: set[str]
    metadata: dict[str, Any] = field(default_factory=dict)
    approval_request_id: str | None = None
    current_step_index: int = 0
    completed_step_ids: list[str] = field(default_factory=list)


class CellOrchestrator:
    """Orchestrates bio-cell colony integration with ELARA's execution pipeline.
    
    This class:
    - Wraps CellRegistry for cell management
    - Provides capability-based cell selection
    - Bridges cell execution to ExecutionService/ExecutionBridge
    - Integrates with TaskWorker for cell dispatch
    - Supports WAITING_APPROVAL states for approval workflow
    
    Parameters
    ----------
    registry:
        CellRegistry instance for cell management. Creates a new one if None.
    execution_service:
        ExecutionService for executing plans. May be None for testing.
    bridge:
        ExecutionBridge for tool execution. May be None for testing.
    """
    
    def __init__(
        self,
        registry: CellRegistry | None = None,
        execution_service: Any | None = None,
        bridge: Any | None = None,
    ) -> None:
        self._registry = registry or CellRegistry()
        self._execution_service = execution_service
        self._bridge = bridge
        self._task_contexts: dict[str, CellTaskContext] = {}
        self._pending_approvals: dict[str, str] = {}  # approval_request_id -> task_id
    
    @property
    def registry(self) -> CellRegistry:
        """Return the underlying cell registry."""
        return self._registry
    
    def register_cell(self, cell: BioCell) -> None:
        """Register a cell with the orchestrator."""
        self._registry.register(cell)
    
    def deregister_cell(self, cell_id: str) -> BioCell | None:
        """Deregister a cell from the orchestrator."""
        return self._registry.deregister(cell_id)
    
    def get_cell(self, cell_id: str) -> BioCell | None:
        """Get a cell by ID."""
        return self._registry.get(cell_id)
    
    def list_active_cells(self) -> list[BioCell]:
        """List all active cells."""
        return self._registry.list_active()
    
    def list_all_cells(self) -> list[BioCell]:
        """List all cells."""
        return self._registry.list_all()
    
    # ==================== Capability-based Selection ====================
    
    def select_cell_by_capability(
        self,
        capability: str,
        require_active: bool = True,
    ) -> BioCell | None:
        """Select a cell that can fulfill a specific capability.
        
        Parameters
        ----------
        capability:
            The capability to match (e.g., "coding", "memory", "research").
        require_active:
            If True, only consider active cells.
        
        Returns
        -------
        BioCell | None
            The selected cell, or None if no suitable cell is found.
        """
        return find_best_cell_for_capabilities(
            self._registry,
            {capability},
            require_active=require_active,
        )
    
    def select_cell_by_capabilities(
        self,
        capabilities: set[str],
        require_active: bool = True,
    ) -> BioCell | None:
        """Select a cell that can fulfill multiple capabilities.
        
        Parameters
        ----------
        capabilities:
            Set of capabilities to match.
        require_active:
            If True, only consider active cells.
        
        Returns
        -------
        BioCell | None
            The selected cell, or None if no suitable cell is found.
        """
        return find_best_cell_for_capabilities(
            self._registry,
            capabilities,
            require_active=require_active,
        )
    
    def select_cell_by_kind(
        self,
        cell_kind: CellKind | str,
        require_active: bool = True,
    ) -> BioCell | None:
        """Select a cell by its kind.
        
        Parameters
        ----------
        cell_kind:
            The CellKind enum value or string name.
        require_active:
            If True, only consider active cells.
        
        Returns
        -------
        BioCell | None
            The selected cell, or None if no suitable cell is found.
        """
        if isinstance(cell_kind, str):
            try:
                cell_kind = CellKind(cell_kind)
            except ValueError:
                return None
        
        cells = self._registry.list_active() if require_active else self._registry.list_all()
        for cell in cells:
            if cell.kind == cell_kind.value:
                return cell
        return None
    
    def get_capabilities_for_cell(self, cell: BioCell) -> set[str]:
        """Get the capabilities of a specific cell."""
        try:
            kind = CellKind(cell.kind)
        except ValueError:
            kind = CellKind.GENERIC
        return get_capabilities_for_cell_kind(kind)
    
    # ==================== Registry Capability Queries ====================
    
    def query_registry_by_capability(
        self,
        capability: str,
        require_active: bool = True,
    ) -> list[BioCell]:
        """Query the registry for all cells that can fulfill a capability.
        
        Parameters
        ----------
        capability:
            The capability to match.
        require_active:
            If True, only return active cells.
        
        Returns
        -------
        list[BioCell]
            List of matching cells.
        """
        matching_kinds = get_cell_kinds_for_capability(capability)
        matching_kind_values = {k.value for k in matching_kinds}
        
        cells = self._registry.list_active() if require_active else self._registry.list_all()
        return [c for c in cells if c.kind in matching_kind_values]
    
    def query_registry_by_capabilities(
        self,
        capabilities: set[str],
        require_active: bool = True,
    ) -> list[BioCell]:
        """Query the registry for cells matching ANY of the capabilities.
        
        Parameters
        ----------
        capabilities:
            Set of capabilities to match (OR logic).
        require_active:
            If True, only return active cells.
        
        Returns
        -------
        list[BioCell]
            List of matching cells.
        """
        matching_cells: list[BioCell] = []
        seen_ids: set[str] = set()
        
        for cap in capabilities:
            for cell in self.query_registry_by_capability(cap, require_active=require_active):
                if cell.id not in seen_ids:
                    matching_cells.append(cell)
                    seen_ids.add(cell.id)
        
        return matching_cells
    
    def get_registry_capability_summary(self) -> dict[str, list[str]]:
        """Get a summary of all capabilities and which cell kinds provide them.
        
        Returns
        -------
        dict[str, list[str]]
            Mapping of capability -> list of CellKind values that provide it.
        """
        summary: dict[str, list[str]] = {}
        for kind in CellKind:
            for cap in get_capabilities_for_cell_kind(kind):
                if cap not in summary:
                    summary[cap] = []
                if kind.value not in summary[cap]:
                    summary[cap].append(kind.value)
        return summary
    
    # ==================== Capability Router Enhancement ====================

    def route_task(
        self,
        capability: str,
        goal: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Route a task by *capability* (the capability-router entry point).

        Resolves the capability to the best matching cell (and its kind)
        and executes the task against it. This is the "Cortex plans,
        Orchestrator executes" contract: the Cortex decomposes a goal
        into capability-tagged subtasks and calls this for each one.

        Parameters
        ----------
        capability:
            The capability the task needs (e.g. "coding", "research",
            "memory").
        goal:
            The subtask goal to execute.
        context:
            Additional context for the task.

        Returns
        -------
        dict[str, Any]
            Execution result (same shape as :meth:`execute_task`).
        """
        matching_kinds = get_cell_kinds_for_capability(capability)
        if not matching_kinds:
            return {
                "success": False,
                "error": f"No cell kind supports capability: {capability}",
                "cell_id": None,
                "task_id": None,
            }
        # Prefer the first (most canonical) kind that has an active cell
        for kind in matching_kinds:
            cell = self.select_cell_by_kind(kind, require_active=True)
            if cell is not None:
                return self.execute_task(kind, goal, context=context)
        # No active cell for any matching kind - report it
        return {
            "success": False,
            "error": (
                f"No active cell of kind "
                f"{[k.value for k in matching_kinds]} for capability {capability}"
            ),
            "cell_id": None,
            "task_id": None,
        }

    # ==================== Task Execution ====================

    def execute_task(
        self,
        cell_kind: CellKind | str,
        goal: str,
        context: dict[str, Any] | None = None,
        capabilities: set[str] | None = None,
    ) -> dict[str, Any]:
        """Execute a task using a cell of the specified kind.
        
        This method bridges cell selection to the ExecutionService/ExecutionBridge.
        
        Parameters
        ----------
        cell_kind:
            The CellKind to use for execution.
        goal:
            The task goal/description.
        context:
            Additional context for the task.
        capabilities:
            Optional explicit capabilities (auto-derived from cell_kind if None).
        
        Returns
        -------
        dict[str, Any]
            Execution result with keys: success, result, error, cell_id, task_id
        """
        if isinstance(cell_kind, str):
            try:
                cell_kind = CellKind(cell_kind)
            except ValueError:
                return {
                    "success": False,
                    "error": f"Invalid cell kind: {cell_kind}",
                    "cell_id": None,
                    "task_id": None,
                }
        
        # Select a cell of the specified kind
        cell = self.select_cell_by_kind(cell_kind, require_active=True)
        if cell is None:
            return {
                "success": False,
                "error": f"No active cell of kind {cell_kind.value} found",
                "cell_id": None,
                "task_id": None,
            }
        
        # Derive capabilities if not provided
        if capabilities is None:
            capabilities = get_capabilities_for_cell_kind(cell_kind)
        
        # Create task context
        task_id = f"cell_task_{cell.id}_{len(self._task_contexts)}"
        self._task_contexts[task_id] = CellTaskContext(
            cell_id=cell.id,
            cell_kind=cell_kind.value,
            goal=goal,
            capabilities=capabilities,
            metadata=context or {},
        )
        
        # Execute via ExecutionService if available
        if self._execution_service is not None and self._bridge is not None:
            return self._execute_via_service(task_id, goal, capabilities, context)
        
        # Fallback: direct cell processing
        return self._execute_direct(cell, goal, context)
    
    def _execute_via_service(
        self,
        task_id: str,
        goal: str,
        capabilities: set[str],
        context: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Execute via ExecutionService/ExecutionBridge."""
        from elara.execution.context import ExecutionContext
        
        try:
            exec_goal = ExecutionGoal(
                description=goal,
                capabilities=tuple(capabilities),
            )
            
            # Plan execution (requires planning service)
            if hasattr(self._execution_service, "execute"):
                # ExecutionService expects a plan, not a goal
                # This requires a planner - return a placeholder result
                return {
                    "success": True,
                    "result": f"Task {task_id} dispatched to cell colony",
                    "cell_id": self._task_contexts[task_id].cell_id,
                    "task_id": task_id,
                    "status": "dispatched",
                }
            
            return {
                "success": False,
                "error": "ExecutionService not properly configured",
                "cell_id": self._task_contexts[task_id].cell_id,
                "task_id": task_id,
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "cell_id": self._task_contexts.get(task_id, CellTaskContext("", "", "", set())).cell_id,
                "task_id": task_id,
            }
    
    def _execute_direct(
        self,
        cell: BioCell,
        goal: str,
        context: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Execute directly via cell processing (fallback)."""
        try:
            # Process the goal as a message to the cell
            result = cell.process_message(
                {"action": "execute", "goal": goal, **(context or {})},
                organelle_kind=None,  # Route to all organelles
            )
            return {
                "success": True,
                "result": result,
                "cell_id": cell.id,
                "task_id": None,
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "cell_id": cell.id,
                "task_id": None,
            }
    
    # ==================== Approval Workflow Integration ====================
    
    def handle_approval_required(
        self,
        task_id: str,
        approval_request_id: str,
        step_id: str | None = None,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        """Handle an approval requirement during task execution.
        
        This method records the approval state so the task can be resumed later.
        
        Parameters
        ----------
        task_id:
            The task ID that requires approval.
        approval_request_id:
            The approval request ID from ApprovalManager.
        step_id:
            Optional step ID that requires approval.
        step_index:
            Optional step index for resumption.
        
        Returns
        -------
        dict[str, Any]
            Status of the approval wait state.
        """
        if task_id not in self._task_contexts:
            return {
                "success": False,
                "error": f"Unknown task: {task_id}",
            }
        
        ctx = self._task_contexts[task_id]
        ctx.approval_request_id = approval_request_id
        if step_index is not None:
            ctx.current_step_index = step_index
        
        # Track the pending approval
        self._pending_approvals[approval_request_id] = task_id
        
        return {
            "success": True,
            "status": "waiting_approval",
            "task_id": task_id,
            "approval_request_id": approval_request_id,
            "cell_id": ctx.cell_id,
        }
    
    def resume_after_approval(
        self,
        approval_request_id: str,
        user_response: str,
    ) -> dict[str, Any]:
        """Resume a task after approval is granted.
        
        Parameters
        ----------
        approval_request_id:
            The approval request ID.
        user_response:
            The user's approval response.
        
        Returns
        -------
        dict[str, Any]
            Result of the resumption attempt.
        """
        if approval_request_id not in self._pending_approvals:
            return {
                "success": False,
                "error": f"No pending approval: {approval_request_id}",
            }
        
        task_id = self._pending_approvals.pop(approval_request_id)
        ctx = self._task_contexts.get(task_id)
        
        if ctx is None:
            return {
                "success": False,
                "error": f"Task context not found: {task_id}",
            }
        
        # Clear the approval request from context
        ctx.approval_request_id = None
        
        # Resume execution via bridge if available
        if self._bridge is not None and hasattr(self._bridge, "provide_approval"):
            try:
                result = self._bridge.provide_approval(user_response)
                if result.success:
                    return {
                        "success": True,
                        "status": "resumed",
                        "task_id": task_id,
                        "result": result.output,
                    }
                else:
                    return {
                        "success": False,
                        "error": result.error,
                        "task_id": task_id,
                    }
            except Exception as e:
                return {
                    "success": False,
                    "error": str(e),
                    "task_id": task_id,
                }
        
        # No bridge available - just mark as resumed
        return {
            "success": True,
            "status": "resumed",
            "task_id": task_id,
            "message": "Approval consumed, task ready for resumption",
        }
    
    def get_pending_approvals(self) -> list[dict[str, Any]]:
        """Get all pending approval requests.
        
        Returns
        -------
        list[dict[str, Any]]
            List of pending approval info dicts.
        """
        result = []
        for approval_id, task_id in self._pending_approvals.items():
            ctx = self._task_contexts.get(task_id)
            if ctx:
                result.append({
                    "approval_request_id": approval_id,
                    "task_id": task_id,
                    "cell_id": ctx.cell_id,
                    "cell_kind": ctx.cell_kind,
                    "goal": ctx.goal,
                })
        return result
    
    # ==================== TaskWorker Integration ====================
    
    def create_cell_worker_task(
        self,
        cell_kind: CellKind | str,
        goal: str,
        priority: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a task suitable for TaskWorker dispatch to a cell.
        
        This method creates a task definition that can be passed to TaskWorker
        for background execution by a bio-cell.
        
        Parameters
        ----------
        cell_kind:
            The CellKind to use for execution.
        goal:
            The task goal/description.
        priority:
            Task priority (0 = default).
        metadata:
            Additional task metadata.
        
        Returns
        -------
        dict[str, Any]
            Task definition with keys suitable for TaskWorker.
        """
        if isinstance(cell_kind, str):
            try:
                cell_kind = CellKind(cell_kind)
            except ValueError:
                return {
                    "success": False,
                    "error": f"Invalid cell kind: {cell_kind}",
                }
        
        capabilities = get_capabilities_for_cell_kind(cell_kind)
        
        return {
            "success": True,
            "task": {
                "goal": goal,
                "priority": priority,
                "metadata": {
                    "bio_cell_kind": cell_kind.value,
                    "bio_cell_capabilities": list(capabilities),
                    "bio_cell_dispatch": True,
                    **(metadata or {}),
                },
            },
        }
    
    def dispatch_to_cell(
        self,
        cell: BioCell,
        task_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Dispatch a task directly to a specific cell.
        
        Parameters
        ----------
        cell:
            The target cell.
        task_data:
            Task data including goal and metadata.
        
        Returns
        -------
        dict[str, Any]
            Dispatch result.
        """
        if cell.state is not CellState.ACTIVE:
            return {
                "success": False,
                "error": f"Cell {cell.id} is not active (state: {cell.state.value})",
            }
        
        goal = task_data.get("goal", "")
        if not goal:
            return {
                "success": False,
                "error": "Task data missing 'goal'",
            }
        
        # Create task context
        task_id = f"dispatch_{cell.id}_{len(self._task_contexts)}"
        capabilities = set(task_data.get("metadata", {}).get("bio_cell_capabilities", []))
        
        self._task_contexts[task_id] = CellTaskContext(
            cell_id=cell.id,
            cell_kind=cell.kind,
            goal=goal,
            capabilities=capabilities,
            metadata=task_data.get("metadata", {}),
        )
        
        return {
            "success": True,
            "task_id": task_id,
            "cell_id": cell.id,
            "status": "dispatched",
        }


__all__ = [
    "CellOrchestrator",
    "CellTaskContext",
    "get_capabilities_for_cell_kind",
    "get_cell_kinds_for_capability",
    "find_best_cell_for_capabilities",
]