"""CORTEX cell — master orchestration for the ELARA colony.

The CortexCell is the colony's central planning and coordination cell
(``kind="cortex"``). It sits above the ``CellOrchestrator``: the Cortex
*plans* (goal decomposition, workflow sequencing, child-cell spawning)
while the orchestrator *executes* (cell selection + task dispatch).

Components
----------
PlanningOrganelle
    Deterministic, keyword-based goal decomposer. Breaks a high-level
    goal into ordered, capability-tagged subtasks without any LLM.
CortexCell
    BioCell subclass (kind="cortex") that:
      - decomposes a goal into subtasks (capability-based routing)
      - routes each subtask through ``CellOrchestrator.route_task()``
      - spawns ephemeral child cells for subtasks when no resident
        cell of the needed kind is available
      - tracks multi-step workflows across cells (WorkflowState)
      - reports to the immune system and respects energy budgets
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from elara.bio.cell import BioCell, CellKind, CellRegistry, CellState, get_cell_kinds_for_capability
from elara.bio.energy import EnergyBudget
from elara.bio.immune import ImmuneSystem
from elara.bio.integration import CellOrchestrator
from elara.bio.morphogenesis import MorphogenesisEngine, CellState as MorphoCellState
from elara.bio.organelle import Organelle


# ===========================================================================
# Goal decomposition
# ===========================================================================

#: Capability hint table. Each keyword (checked as a case-insensitive
#: substring of the goal) maps to a canonical capability + CellKind.
#: Order matters: first match wins per subtask, so put the more
#: specific keywords first. Overlapping keywords (e.g. "build" is in
#: coding, "verify" in verification) are resolved by ordering:
#: device/sensory/verification/memory/youtube come before research/coding
#: so compound goals like "verify the build" classify as verification.
_CAPABILITY_HINTS: list[tuple[tuple[str, ...], str, CellKind]] = [
    (("device", "hardware", "peripheral", "print", "scan", "bluetooth"),
     "device_management", CellKind.LIMB),
    (("speak", "listen", "voice", "audio", "transcri", "record"),
     "perception", CellKind.SENSORY),
    (("test", "verify", "validate", "check", "qa", "review", "inspect"),
     "verification", CellKind.QUALITY),
    (("remember", "recall", "store", "memory", "recall.", "forget",
      "learn", "history"),
     "memory", CellKind.HIPPOCAMPUS),
    (("video", "youtube", "upload", "publish", "stream", "content",
      "thumbnail", "channel"),
     "youtube", CellKind.CREATOR),
    (("research", "search", "find", "look up", "lookup", "investigate",
      "gather", "browse", "web", "url", "news"),
     "research", CellKind.SCOUT),
    (("code", "implement", "build", "write", "develop", "function",
      "class", "module", "script", "program", "feature", "refactor"),
     "coding", CellKind.ARTISAN),
    (("run", "execute", "dispatch", "perform", "handle", "process",
      "task", "job"),
     "task_execution", CellKind.EXECUTOR),
]


def infer_capability(goal: str) -> tuple[str, CellKind | None]:
    """Infer the primary capability + cell kind for a goal string.

    Pure keyword matching with word boundaries (deterministic, no LLM).
    Falls back to ``("task_execution", CellKind.EXECUTOR)`` when nothing matches.

    Parameters
    ----------
    goal:
        The subtask description to classify.

    Returns
    -------
    tuple[str, CellKind | None]
        (capability, best_cell_kind)
    """
    import re

    text = goal.lower()
    for keywords, capability, kind in _CAPABILITY_HINTS:
        for kw in keywords:
            # Use word boundary to avoid false matches like "test" in "latest"
            if re.search(rf"\b{re.escape(kw)}\b", text):
                return capability, kind
    return "task_execution", CellKind.EXECUTOR


def split_subtasks(goal: str) -> list[str]:
    """Split a high-level goal into raw subtask phrases.

    Splits on explicit conjunction boundaries (newlines, ';', ' and then',
    ' then ', ' after ', ' and ' at sentence level). A single-phrase goal
    returns a one-element list.
    """
    import re

    text = goal.strip()
    if not text:
        return []

    # Normalize: split on newlines and semicolons first
    parts = re.split(r"[\n;]+", text)
    # Then on " then " / " after " / " and then " boundaries (case-insensitive)
    expanded: list[str] = []
    for part in parts:
        expanded.extend(re.split(r"\s+then\s+|\s+after\s+|\s+and then\s+", part, flags=re.IGNORECASE))

    subtasks = [s.strip(" ,") for s in expanded if s.strip()]
    # Collapse duplicates while preserving order
    seen: set[str] = set()
    result: list[str] = []
    for s in subtasks:
        key = s.lower()
        if key not in seen:
            seen.add(key)
            result.append(s)
    return result or [text]


@dataclass
class SubTask:
    """A single decomposed subtask with routing information."""

    id: str
    description: str
    capability: str
    cell_kind: CellKind
    depends_on: list[str] = field(default_factory=list)
    status: str = "pending"  # pending | running | done | failed | skipped
    result: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "capability": self.capability,
            "cell_kind": self.cell_kind.value,
            "depends_on": list(self.depends_on),
            "status": self.status,
            "result": self.result,
        }


@dataclass
class PlanningOrganelle(Organelle):
    """Deterministic goal-decomposition organelle.

    Stores the decomposition history and applies the keyword-based
    capability inference. Pure logic — no I/O, no LLM.
    """

    kind: str = "planning"
    decompositions: list[str] = field(default_factory=list)

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Handle planning actions."""
        action = payload.get("action", "decompose")
        self._adjust_workload(0.1)
        if action == "decompose":
            goal = payload.get("goal", "")
            self.decompositions.append(goal)
            subtasks = split_subtasks(goal)
            return {
                "status": "decomposed",
                "goal": goal,
                "subtasks": subtasks,
                "count": len(subtasks),
            }
        if action == "classify":
            goal = payload.get("goal", "")
            capability, kind = infer_capability(goal)
            return {
                "status": "classified",
                "goal": goal,
                "capability": capability,
                "cell_kind": kind.value if kind else None,
            }
        self._adjust_workload(0.05)
        return {"status": "unknown_action", "action": action}


# ===========================================================================
# Workflow state management
# ===========================================================================

class WorkflowState(str, Enum):
    """Lifecycle states for a cross-cell workflow."""
    PLANNED = "planned"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class Workflow:
    """A multi-step, cross-cell workflow tracked by the Cortex.

    Records every subtask, its assigned cell, execution order, and
    aggregated results so a workflow can be inspected, resumed, or
    reported on after the fact.
    """

    id: str
    goal: str
    state: WorkflowState = WorkflowState.PLANNED
    subtasks: list[SubTask] = field(default_factory=list)
    results: dict[str, Any] = field(default_factory=dict)  # subtask_id -> orchestrator result
    approvals: dict[str, str] = field(default_factory=dict)  # subtask_id -> approval_request_id
    created_at: float = 0.0

    # ---- progress ----
    @property
    def total(self) -> int:
        return len(self.subtasks)

    @property
    def done(self) -> int:
        return sum(1 for s in self.subtasks if s.status == "done")

    @property
    def failed(self) -> int:
        return sum(1 for s in self.subtasks if s.status == "failed")

    @property
    def pending(self) -> int:
        return sum(1 for s in self.subtasks if s.status in ("pending", "running"))

    @property
    def progress(self) -> float:
        """Completion fraction in [0, 1]."""
        if not self.subtasks:
            return 0.0
        return self.done / self.total

    def next_subtask(self) -> SubTask | None:
        """Next runnable subtask: pending, and all its deps done."""
        for s in self.subtasks:
            if s.status != "pending":
                continue
            deps_met = all(
                t.status == "done" for t in self.subtasks if t.id in s.depends_on
            )
            if deps_met:
                return s
        return None

    def is_terminal(self) -> bool:
        return self.state in (WorkflowState.COMPLETED, WorkflowState.FAILED, WorkflowState.CANCELLED)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "goal": self.goal,
            "state": self.state.value,
            "total": self.total,
            "done": self.done,
            "failed": self.failed,
            "pending": self.pending,
            "progress": round(self.progress, 3),
            "subtasks": [s.to_dict() for s in self.subtasks],
            "results": dict(self.results),
            "approvals": dict(self.approvals),
        }


# ===========================================================================
# CortexCell
# ===========================================================================

class CortexCell(BioCell):
    """Master orchestration cell for the ELARA colony.

    The Cortex plans high-level goals: it decomposes them into
    capability-tagged subtasks, routes each through the
    ``CellOrchestrator`` (which selects the right cell and executes),
    spawns ephemeral child cells when a capability has no resident
    provider, tracks cross-cell workflow state, reports anomalies to
    the immune system, and respects its energy budget allocation.

    Parameters
    ----------
    id:
        Unique cell id (auto-generated if not provided).
    orchestrator:
        The CellOrchestrator to route execution through. Created with
        a fresh registry if None.
    immune:
        ImmuneSystem for anomaly reporting. Optional.
    energy_budget:
        Shared EnergyBudget. The Cortex registers itself with its
        priority. Optional.
    morphogenesis:
        MorphogenesisEngine for scaling requests. Optional.
    child_factory:
        Callable ``(CellKind) -> BioCell`` used to spawn ephemeral
        child cells. Defaults to a factory that builds minimal
        BioCells of the requested kind.
    energy_priority:
        Priority for the Cortex's energy allocation (higher = kept
        longer under pressure).
    """

    def __init__(
        self,
        id: str | None = None,
        name: str = "cortex",
        orchestrator: CellOrchestrator | None = None,
        immune: ImmuneSystem | None = None,
        energy_budget: EnergyBudget | None = None,
        morphogenesis: MorphogenesisEngine | None = None,
        child_factory: Callable[[CellKind], BioCell] | None = None,
        energy_priority: int = 10,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        cell_id = id or f"cortex_{uuid.uuid4().hex[:8]}"
        super().__init__(
            id=cell_id,
            name=name,
            kind=CellKind.CORTEX.value,
            metadata=metadata or {},
        )

        self._orchestrator = orchestrator or CellOrchestrator(registry=CellRegistry())
        self._immune = immune
        self._energy = energy_budget
        self._morphogenesis = morphogenesis
        self._energy_priority = energy_priority
        self._child_factory = child_factory or self._default_child_factory

        # Organelles
        self._planning = PlanningOrganelle(
            id=f"{cell_id}_planning",
            name="planning_organelle",
            kind="planning",
            capacity=1.0,
        )
        self.add_organelle(self._planning)

        # State
        self._workflows: dict[str, Workflow] = {}
        self._children: dict[str, BioCell] = {}  # cell_id -> ephemeral child
        self._spawn_count = 0

    # ------------------------------------------------------------------ properties
    @property
    def orchestrator(self) -> CellOrchestrator:
        return self._orchestrator

    @property
    def planning(self) -> PlanningOrganelle:
        return self._planning

    @property
    def workflows(self) -> dict[str, Workflow]:
        return dict(self._workflows)

    @property
    def child_cells(self) -> dict[str, BioCell]:
        """Ephemeral child cells spawned by this Cortex."""
        return dict(self._children)

    # ------------------------------------------------------------------ registration
    def register_with_colony(self, registry: CellRegistry | None = None) -> None:
        """Register the Cortex (and optionally its energy consumer) with
        the colony registry and energy budget.

        Parameters
        ----------
        registry:
            Colony registry. Defaults to the orchestrator's registry.
        """
        target = registry or self._orchestrator.registry
        target.register(self)

        if self._energy is not None:
            self._energy.register(self.id, priority=self._energy_priority)
        return None

    def startup(self) -> None:
        """Activate the cell and register with the colony.

        Idempotent: safe to call repeatedly.
        """
        if self.state is not CellState.ACTIVE:
            self.activate()
        self.register_with_colony()

    # ------------------------------------------------------------------ energy
    def request_energy(self, amount: float, timestamp: float | None = None) -> bool:
        """Allocate energy from the shared budget.

        Returns True if the allocation succeeded. Returns True (no-op)
        when no budget is configured.
        """
        if self._energy is None:
            return True
        return self._energy.allocate(self.id, amount, timestamp=timestamp)

    def release_energy(self, amount: float, timestamp: float | None = None) -> None:
        """Return energy to the shared budget."""
        if self._energy is not None:
            self._energy.release(self.id, amount, timestamp=timestamp)

    def energy_pressure(self) -> float:
        """Current colony energy pressure in [0, 1] (1 = fully loaded)."""
        return self._energy.pressure() if self._energy is not None else 0.0

    def has_energy(self, amount: float) -> bool:
        """Whether the budget can absorb another *amount* without pressure
        exceeding 1.0 (i.e. within capacity). No budget => always True."""
        if self._energy is None:
            return True
        return (self._energy.total_allocated() + amount) <= self._energy.total_capacity

    # ------------------------------------------------------------------ immune
    def report_anomaly(self, note: str, is_error: bool = True) -> None:
        """Report an anomaly to the immune system, flagging this cell."""
        if self._immune is None:
            return
        self._immune.record_message(self.id, is_error=is_error)

    def is_quarantined(self) -> bool:
        """Whether the immune system has quarantined this cell."""
        if self._immune is None:
            return False
        return self._immune.is_quarantined(self.id)

    # ------------------------------------------------------------------ goal decomposition
    def decompose_goal(self, goal: str) -> list[SubTask]:
        """Decompose a high-level goal into capability-tagged subtasks.

        Parameters
        ----------
        goal:
            The high-level goal description.

        Returns
        -------
        list[SubTask]
            Ordered subtasks, each tagged with its inferred capability
            and target cell kind.
        """
        raw = split_subtasks(goal)
        subtasks: list[SubTask] = []
        for i, phrase in enumerate(raw):
            capability, kind = infer_capability(phrase)
            st = SubTask(
                id=f"st_{uuid.uuid4().hex[:8]}",
                description=phrase,
                capability=capability,
                cell_kind=kind or CellKind.EXECUTOR,
            )
            # Linear dependency: each subtask depends on the previous
            # one (sequential workflow).
            if i > 0:
                st.depends_on.append(subtasks[-1].id)
            subtasks.append(st)
        return subtasks

    # ------------------------------------------------------------------ child spawning
    @staticmethod
    def _default_child_factory(kind: CellKind) -> BioCell:
        """Default ephemeral child: a minimal BioCell of the requested kind."""
        return BioCell(
            id=f"child_{kind.value}_{uuid.uuid4().hex[:8]}",
            name=f"child-{kind.value}",
            kind=kind.value,
            metadata={"ephemeral": True, "parent": "cortex"},
        )

    def spawn_child(self, kind: CellKind, purpose: str = "") -> BioCell:
        """Spawn an ephemeral child cell for a specific subtask.

        The child is activated and registered with the colony registry
        so the orchestrator can select it. It is tracked in
        :pyattr:`child_cells`.

        Parameters
        ----------
        kind:
            The CellKind for the child.
        purpose:
            Human-readable reason for the spawn (stored in metadata).

        Returns
        -------
        BioCell
            The activated ephemeral child cell.
        """
        child = self._child_factory(kind)
        child.metadata["purpose"] = purpose
        child.metadata["spawned_by"] = self.id
        child.activate()
        self._children[child.id] = child
        self._spawn_count += 1

        # Register with the colony so the orchestrator can route to it
        self._orchestrator.register_cell(child)

        # Register with morphogenesis engine if present
        if self._morphogenesis is not None:
            self._morphogenesis.organism_state.cells[child.id] = MorphoCellState(
                cell_id=child.id
            )
            self._morphogenesis.update_cell_load(child.id, 0.1)

        self._planning._adjust_workload(0.05)
        return child

    def reap_children(self, keep_active: bool = False) -> list[str]:
        """Terminate ephemeral children that are done.

        By default reaps all tracked children (demises + deregisters).
        With ``keep_active=True``, only reaps non-active (deceased)
        children.

        Parameters
        ----------
        keep_active:
            If True, only reap children that are no longer active.

        Returns
        -------
        list[str]
            Ids of the reaped children.
        """
        reaped: list[str] = []
        for cell_id, child in list(self._children.items()):
            if keep_active and child.state is CellState.ACTIVE:
                continue
            if child.state is not CellState.DECEASED:
                try:
                    child.demise()
                except (ValueError, RuntimeError):
                    pass
            self._orchestrator.deregister_cell(cell_id)
            del self._children[cell_id]
            reaped.append(cell_id)
        return reaped

    # ------------------------------------------------------------------ workflow lifecycle
    def create_workflow(self, goal: str, now: float = 0.0) -> Workflow:
        """Create a workflow from a goal: decompose into subtasks.

        Parameters
        ----------
        goal:
            High-level goal to decompose.
        now:
            Timestamp for the workflow (deterministic tests).

        Returns
        -------
        Workflow
            The new workflow (state=PLANNED).
        """
        wf = Workflow(id=f"wf_{uuid.uuid4().hex[:8]}", goal=goal, created_at=now)
        wf.subtasks = self.decompose_goal(goal)
        self._workflows[wf.id] = wf
        return wf

    def get_workflow(self, workflow_id: str) -> Workflow | None:
        """Fetch a workflow by id."""
        return self._workflows.get(workflow_id)

    def list_workflows(self) -> list[Workflow]:
        """All tracked workflows."""
        return list(self._workflows.values())

    def cancel_workflow(self, workflow_id: str) -> bool:
        """Cancel a workflow (no further subtasks will run)."""
        wf = self._workflows.get(workflow_id)
        if wf is None or wf.is_terminal():
            return False
        wf.state = WorkflowState.CANCELLED
        for s in wf.subtasks:
            if s.status == "pending":
                s.status = "skipped"
        return True

    # ------------------------------------------------------------------ execution / routing
    def route_task(
        self,
        capability_or_kind: str,
        goal: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Route a single subtask to the orchestrator for execution.

        This is the bridge between the Cortex (planning) and the
        orchestrator (execution). Accepts either a capability name or
        a cell kind string; resolves it to a CellKind, spawning an
        ephemeral child cell if no resident active cell of that kind
        exists.

        Parameters
        ----------
        capability_or_kind:
            A capability name (e.g. "coding") or cell kind (e.g. "artisan").
        goal:
            The subtask goal to execute.
        context:
            Extra context passed to the orchestrator.

        Returns
        -------
        dict
            The orchestrator's execution result.
        """
        kind = self._resolve_kind(capability_or_kind)
        if kind is None:
            if self._immune is not None:
                self._immune.record_message(self.id, is_error=True)
            return {
                "success": False,
                "error": f"Could not resolve kind from '{capability_or_kind}'",
                "cell_id": None,
                "task_id": None,
            }

        # Ensure a resident active cell of this kind exists; spawn if not
        cell = self._orchestrator.select_cell_by_kind(kind, require_active=True)
        spawned: BioCell | None = None
        if cell is None:
            spawned = self.spawn_child(kind, purpose=f"route:{goal}")

        result = self._orchestrator.execute_task(
            kind, goal, context=context or {}
        )

        # Report to immune system: record the outcome
        is_error = not result.get("success", False)
        if self._immune is not None:
            self._immune.record_message(self.id, is_error=is_error)

        # Release energy after the subtask completes
        self._adjust_planning_workload(0.05)
        return result

    def _resolve_kind(self, capability_or_kind: str) -> CellKind | None:
        """Resolve a capability or cell kind string to a CellKind."""
        # Direct kind match?
        try:
            return CellKind(capability_or_kind)
        except ValueError:
            pass
        # Capability -> kinds (pick the most specific / first)
        kinds = get_cell_kinds_for_capability(capability_or_kind)
        # Prefer concrete worker kinds over CORTEX itself
        if kinds:
            concrete = [k for k in kinds if k is not CellKind.CORTEX]
            return (concrete or kinds)[0]
        return None

    def execute_workflow(self, workflow_id: str) -> dict[str, Any]:
        """Execute all runnable subtasks of a workflow in dependency order.

        Routes each subtask through the orchestrator (spawning child
        cells when needed) and aggregates results. Stops early if a
        subtask fails (downstream dependents are skipped).

        Parameters
        ----------
        workflow_id:
            The workflow to execute.

        Returns
        -------
        dict
            Summary: success, state, per-subtask results.
        """
        wf = self._workflows.get(workflow_id)
        if wf is None:
            return {"success": False, "error": f"Unknown workflow: {workflow_id}",
                    "workflow_id": workflow_id}
        if wf.is_terminal():
            return {"success": False, "error": "Workflow already terminal",
                    "state": wf.state.value, "workflow_id": workflow_id}

        wf.state = WorkflowState.RUNNING
        errors: list[str] = []

        # Iterate to a fixpoint: run any subtask whose deps are satisfied
        progressed = True
        while progressed:
            progressed = False
            for st in wf.subtasks:
                if st.status != "pending":
                    continue
                deps_met = all(
                    t.status == "done" for t in wf.subtasks if t.id in st.depends_on
                )
                if not deps_met:
                    continue
                # Run it
                st.status = "running"
                result = self.route_task(st.capability, st.description)
                wf.results[st.id] = result
                if result.get("success"):
                    st.status = "done"
                    st.result = result
                else:
                    st.status = "failed"
                    st.result = result
                    errors.append(f"{st.description}: {result.get('error', 'unknown')}")
                    # Mark all downstream dependents as skipped
                    self._skip_downstream(wf, st.id)
                progressed = True
            # Safety: if a pass made no changes and there are still pending
            # subtasks with unmet deps, break (circular/unresolvable)
            if not progressed:
                break

        # Determine final state
        if wf.failed > 0:
            wf.state = WorkflowState.FAILED
            overall_success = False
        else:
            # Any pending (unrunnable) subtasks?
            if wf.pending > 0:
                for st in wf.subtasks:
                    if st.status == "pending":
                        st.status = "skipped"
                wf.state = WorkflowState.FAILED
                overall_success = False
            else:
                wf.state = WorkflowState.COMPLETED
                overall_success = True

        # Report final outcome to immune system
        if self._immune is not None:
            self._immune.record_message(self.id, is_error=not overall_success)

        return {
            "success": overall_success,
            "state": wf.state.value,
            "workflow_id": wf.id,
            "done": wf.done,
            "failed": wf.failed,
            "progress": round(wf.progress, 3),
            "results": dict(wf.results),
            "errors": errors,
        }

    def _skip_downstream(self, wf: Workflow, failed_id: str) -> None:
        """Mark all transitive dependents of a failed subtask as skipped.

        Propagates to a fixpoint: a skipped task blocks its dependents,
        which are skipped too, and so on.
        """
        blocked: set[str] = {failed_id}
        changed = True
        while changed:
            changed = False
            for st in wf.subtasks:
                if st.status == "pending" and any(dep in blocked for dep in st.depends_on):
                    st.status = "skipped"
                    blocked.add(st.id)
                    changed = True

    def _adjust_planning_workload(self, delta: float) -> None:
        self._planning._adjust_workload(delta)

    # ------------------------------------------------------------------ morphogenesis
    def request_scaling(self, load: float) -> dict[str, Any]:
        """Request a scaling decision from the morphogenesis engine.

        Records the current load sample and asks the engine to decide
        on a reconfiguration. Returns the decision as a dict.

        Parameters
        ----------
        load:
            Current total load (0-1).
        """
        if self._morphogenesis is None:
            return {"success": False, "error": "No morphogenesis engine configured"}
        self._morphogenesis.record_load(
            timestamp=self._morphogenesis._current_time + 1.0,
            workload_profile={"cortex": load},
        )
        decision = self._morphogenesis.decide_reconfiguration(
            timestamp=self._morphogenesis._current_time + 1.0
        )
        return {
            "success": True,
            "action": decision.action.name,
            "target": decision.target,
            "reason": decision.reason,
        }

    # ------------------------------------------------------------------ health / monitoring
    def colony_report(self) -> dict[str, Any]:
        """A monitoring snapshot of the Cortex and its colony.

        Combines health, workflow stats, child cells, energy pressure,
        and immune status into a single report for observability.
        """
        active_children = [
            cid for cid, c in self._children.items()
            if c.state is CellState.ACTIVE
        ]
        return {
            "cell_id": self.id,
            "kind": self.kind,
            "state": self.state.value,
            "health": self.health(),
            "workflows": {
                wf_id: {"state": wf.state.value, "progress": round(wf.progress, 3),
                        "done": wf.done, "failed": wf.failed}
                for wf_id, wf in self._workflows.items()
            },
            "total_workflows": len(self._workflows),
            "children_spawned": self._spawn_count,
            "active_children": len(active_children),
            "energy_pressure": round(self.energy_pressure(), 3),
            "quarantined": self.is_quarantined(),
            "organelles": [o.kind for o in self.list_organelles()],
        }

    # ------------------------------------------------------------------ message routing
    def process_message(
        self,
        payload: dict[str, Any],
        organelle_kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Route cortex actions; delegate everything else to parent."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot process messages on a deceased cell")
        action = payload.get("action", "")

        if action == "decompose":
            goal = payload.get("goal", "")
            subtasks = self.decompose_goal(goal)
            return [{"status": "decomposed", "goal": goal,
                     "subtasks": [s.to_dict() for s in subtasks],
                     "count": len(subtasks)}]
        if action == "classify":
            goal = payload.get("goal", "")
            cap, kind = infer_capability(goal)
            return [{"status": "classified", "goal": goal, "capability": cap,
                     "cell_kind": kind.value if kind else None}]
        if action == "route":
            res = self.route_task(payload.get("capability", ""), payload.get("goal", ""))
            return [res]
        if action == "execute_workflow":
            res = self.execute_workflow(payload.get("workflow_id", ""))
            return [res]
        if action == "report":
            return [self.colony_report()]
        if action == "spawn":
            kind_str = payload.get("kind", "executor")
            try:
                kind = CellKind(kind_str)
            except ValueError:
                return [{"status": "error", "error": f"Invalid kind: {kind_str}"}]
            child = self.spawn_child(kind, purpose=payload.get("purpose", ""))
            return [{"status": "spawned", "child_id": child.id, "kind": kind.value}]
        return super().process_message(payload, organelle_kind)


__all__ = [
    "CortexCell",
    "PlanningOrganelle",
    "SubTask",
    "Workflow",
    "WorkflowState",
    "infer_capability",
    "split_subtasks",
]
