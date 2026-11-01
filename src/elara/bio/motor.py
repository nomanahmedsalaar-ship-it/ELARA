"""MOTOR cell — consent-gated action execution for the ELARA colony (Phase 12).

The MotorCell is the colony's motor/effector organ (``kind=\"limb\"``).
It bridges the bio-cell colony to ELARA's tool execution layer, enforcing
a strict consent-gate on every mutating action:

  - ToolSafetyPolicy classifies tools (read-only, controlled-write, restricted)
  - ApprovalManager produces deterministic ``ApprovalDecision`` tokens
  - ToolExecutor runs the tool only when the safety policy allows it

Every tool invocation produces an audit record (``ActionRecord``) that the
ImmuneSystem can consume for anomaly detection.

Components
----------
ActionOrganelle
    Wraps a ``ToolRegistry`` + ``ToolExecutor`` and runs tool calls with
    safety-policy validation.  Tracks per-tool invocation counts and last
    results so the MotorCell can report execution history.
ConsentOrganelle
    Manages the consent/approval lifecycle: creates ``ApprovalRequest``,
    stores ``ApprovalDecision`` tokens, and enforces single-use consumption.
    Read-only tools bypass the consent gate; controlled-write and restricted
    tools require a deterministic approval decision.
ActionRecord
    Typed audit log entry for every tool invocation (tool name, arguments,
    approval decision, result success, duration, and energy cost).
MotorCell
    BioCell subclass (kind=\"limb\") wiring the organelles to the
    CellOrchestrator, ImmuneSystem, EnergyBudget, MorphogenesisEngine
    and the cell communication bus.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from elara.bio.cell import BioCell, CellKind, CellRegistry, CellState
from elara.bio.energy import EnergyBudget
from elara.bio.immune import ImmuneSystem
from elara.bio.morphogenesis import MorphogenesisEngine
from elara.bio.organelle import CommunicationOrganelle, Organelle


# ===========================================================================
# Typed audit record
# ===========================================================================


@dataclass
class ActionRecord:
    """Immutable audit record for one tool invocation."""

    action_id: str
    tool_name: str
    arguments: dict[str, Any]
    approval_decision: dict[str, Any] | None
    consented: bool
    result_success: bool
    result_output: str
    result_error: str | None
    duration_ms: int
    energy_cost: float
    timestamp: float


# ===========================================================================
# ActionOrganelle — tool execution with safety policy
# ===========================================================================


@dataclass
class ActionOrganelle(Organelle):
    """Executes tools via the consent-gated ToolExecutor.

    Wraps a ``ToolRegistry`` + ``ToolExecutor`` + ``ToolSafetyPolicy``.
    Every call is validated by the safety policy and produces an
    ``ActionRecord`` for audit.
    """

    kind: str = "action"
    _executor: Any = field(default=None, repr=False)
    _registry: Any = field(default=None, repr=False)
    _safety_policy: Any = field(default=None, repr=False)
    _records: list[ActionRecord] = field(default_factory=list, repr=False)
    _invocation_counts: dict[str, int] = field(default_factory=dict, repr=False)
    max_history: int = 200

    def set_executor(self, executor: Any) -> None:
        """Inject a configured ToolExecutor (and its registry / policy)."""
        self._executor = executor
        self._registry = getattr(executor, "registry", None)
        self._safety_policy = getattr(executor, "safety_policy", None)

    def get_available_tools(self) -> list[str]:
        """Return names of all registered tools."""
        if self._registry is None:
            return []
        return list(self._registry._tools.keys())

    def classify_tool(self, tool_name: str) -> str:
        """Return the safety class for *tool_name*: 'read_only',
        'controlled_write', 'restricted', or 'unknown'."""
        if self._safety_policy is None:
            return "unknown"
        if tool_name in self._safety_policy.READ_ONLY_TOOLS:
            return "read_only"
        if tool_name in self._safety_policy.CONTROLLED_WRITE_TOOLS:
            return "controlled_write"
        if tool_name in self._safety_policy.RESTRICTED_TOOLS:
            return "restricted"
        return "unknown"

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        approval: Any | None = None,
        decision: dict[str, Any] | None = None,
    ) -> ActionRecord:
        """Execute *tool_name* via the consent gate and return an audit record.

        If no executor is configured, returns a record with
        ``result_success=False`` and a descriptive error.

        *decision* is consent metadata produced by the ConsentOrganelle;
        when provided it is recorded in the audit trail and its
        ``granted`` flag overrides the default consented state.
        """
        action_id = f"act_{uuid.uuid4().hex[:12]}"
        arguments = arguments or {}
        t0 = time.monotonic()

        # Default: read-only tools bypass consent; writes require approval.
        consented = bool(decision.get("granted")) if decision is not None else True
        if decision is not None:
            decision_meta = decision
        elif approval is not None and hasattr(approval, "approval_decision"):
            if approval.approval_decision is not None:
                d = approval.approval_decision
                decision_meta = {
                    "request_id": d.request_id,
                    "execution_decision": d.execution_decision,
                    "policy_result": d.policy_result,
                    "reason": d.reason,
                }
                consented = d.execution_decision
            else:
                decision_meta = None
        else:
            decision_meta = None

        if self._executor is None:
            elapsed = int((time.monotonic() - t0) * 1000)
            record = ActionRecord(
                action_id=action_id,
                tool_name=tool_name,
                arguments=arguments,
                approval_decision=decision_meta,
                consented=consented,
                result_success=False,
                result_output="",
                result_error="No tool executor configured",
                duration_ms=elapsed,
                energy_cost=0.0,
                timestamp=time.time(),
            )
            self._store_record(record)
            return record

        result = self._executor.execute(
            tool_name, arguments=arguments, approval=approval
        )
        elapsed = int((time.monotonic() - t0) * 1000)

        # Estimate energy cost: writes cost more than reads.
        safety_class = self.classify_tool(tool_name)
        energy_cost = {"controlled_write": 0.3, "restricted": 0.5}.get(
            safety_class, 0.1
        )
        self._adjust_workload(energy_cost)

        record = ActionRecord(
            action_id=action_id,
            tool_name=tool_name,
            arguments=arguments,
            approval_decision=decision_meta,
            consented=consented,
            result_success=result.success,
            result_output=result.output if result.success else "",
            result_error=result.error if not result.success else None,
            duration_ms=elapsed,
            energy_cost=energy_cost,
            timestamp=time.time(),
        )
        self._store_record(record)

        # Track per-tool invocation count
        self._invocation_counts[tool_name] = (
            self._invocation_counts.get(tool_name, 0) + 1
        )

        return record

    def _store_record(self, record: ActionRecord) -> None:
        self._records.append(record)
        if len(self._records) > self.max_history:
            self._records = self._records[-self.max_history :]

    def get_history(
        self,
        tool_name: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Return recent action records (optionally filtered by tool name)."""
        records = self._records
        if tool_name is not None:
            records = [r for r in records if r.tool_name == tool_name]
        return [
            {
                "action_id": r.action_id,
                "tool_name": r.tool_name,
                "consented": r.consented,
                "success": r.result_success,
                "error": r.result_error,
                "duration_ms": r.duration_ms,
                "energy_cost": r.energy_cost,
            }
            for r in records[-limit:]
        ]

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "execute")

        if action == "execute":
            rec = self.execute(
                tool_name=payload["tool_name"],
                arguments=payload.get("arguments"),
                approval=payload.get("approval"),
            )
            return {
                "status": "ok" if rec.result_success else "error",
                "action_id": rec.action_id,
                "output": rec.result_output,
                "error": rec.result_error,
            }

        if action == "classify":
            return {
                "status": "ok",
                "class": self.classify_tool(payload.get("tool_name", "")),
            }

        if action == "available_tools":
            return {"status": "ok", "tools": self.get_available_tools()}

        if action == "history":
            return {
                "status": "ok",
                "records": self.get_history(
                    tool_name=payload.get("tool_name"),
                    limit=payload.get("limit", 50),
                ),
            }

        if action == "invocation_counts":
            return {"status": "ok", "counts": dict(self._invocation_counts)}

        return {"status": "unknown_action", "action": action}


# ===========================================================================
# ConsentOrganelle — approval lifecycle management
# ===========================================================================


@dataclass
class ConsentOrganelle(Organelle):
    """Manages the consent/approval lifecycle for tool execution.

    Wraps ``ApprovalManager`` (or a mock) to create requests, store
    decisions, and produce ``ToolApproval`` tokens that the
    ``ActionOrganelle`` passes to the executor.
    """

    kind: str = "consent"
    _approval_manager: Any = field(default=None, repr=False)
    _decisions: list[dict[str, Any]] = field(default_factory=list, repr=False)
    max_decisions: int = 100

    def set_approval_manager(self, manager: Any) -> None:
        """Inject an ApprovalManager for deterministic approvals."""
        self._approval_manager = manager

    def request_consent(
        self,
        tool_name: str,
        target: str = "",
        user_response: str | None = None,
    ) -> dict[str, Any]:
        """Create an approval request and optionally resolve it immediately.

        Returns the decision metadata.  If *user_response* is ``"yes"``
        or ``"approved"``, the decision is granted; otherwise it is
        rejected.
        """
        if self._approval_manager is None:
            # Fallback: deterministic inline approval.
            granted = user_response is not None and user_response.lower() in (
                "yes",
                "approved",
                "allow",
                "go",
            )
            decision_meta = {
                "request_id": f"dec_{uuid.uuid4().hex[:8]}",
                "tool_name": tool_name,
                "target": target,
                "granted": granted,
                "user_response": user_response or "",
            }
            self._decisions.append(decision_meta)
            if len(self._decisions) > self.max_decisions:
                self._decisions = self._decisions[-self.max_decisions :]
            self._adjust_workload(0.05)
            return decision_meta

        # Real ApprovalManager path
        req = self._approval_manager.create_request(
            action=tool_name,
            target=target or "<unknown>",
        )
        if user_response is not None:
            decision = self._approval_manager.handle_response(
                req.request_id, user_response
            )
            decision_meta = {
                "request_id": decision.request_id,
                "tool_name": tool_name,
                "target": target,
                "granted": decision.execution_decision,
                "policy_result": decision.policy_result,
                "user_response": user_response,
            }
        else:
            decision_meta = {
                "request_id": req.request_id,
                "tool_name": tool_name,
                "target": target,
                "granted": False,
                "pending": True,
                "user_response": None,
            }
        self._decisions.append(decision_meta)
        if len(self._decisions) > self.max_decisions:
            self._decisions = self._decisions[-self.max_decisions :]
        self._adjust_workload(0.08)
        return decision_meta

    def get_consent_history(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(self._decisions[-limit:])

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "request_consent")

        if action == "request_consent":
            result = self.request_consent(
                tool_name=payload.get("tool_name", ""),
                target=payload.get("target", ""),
                user_response=payload.get("user_response"),
            )
            return {"status": "ok", "decision": result}

        if action == "consent_history":
            return {
                "status": "ok",
                "decisions": self.get_consent_history(
                    limit=payload.get("limit", 50)
                ),
            }

        if action == "status":
            return {
                "status": "ok",
                "has_manager": self._approval_manager is not None,
                "decisions_count": len(self._decisions),
            }

        return {"status": "unknown_action", "action": action}


# ===========================================================================
# NucleusOrganelle — identity for the MotorCell
# ===========================================================================


@dataclass
class MotorNucleusOrganelle(Organelle):
    """Identity organelle for the motor cell."""

    kind: str = "nucleus"

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        action = payload.get("action", "identity")
        if action == "identity":
            return {
                "status": "ok",
                "cell_id": self.metadata.get("cell_id", ""),
                "cell_name": self.metadata.get("cell_name", ""),
                "kind": self.metadata.get("cell_kind", "limb"),
            }
        return {"status": "unknown_action", "action": action}


# ===========================================================================
# MotorCell
# ===========================================================================


class MotorCell(BioCell):
    """Motor/action execution cell for the ELARA colony.

    Extends BioCell (kind="limb") with ActionOrganelle and ConsentOrganelle,
    wiring them to the CellOrchestrator, ImmuneSystem, EnergyBudget,
    MorphogenesisEngine, and the cell communication bus.

    All tool invocations flow through the consent gate:
    1. MotorCell.execute_tool() calls ConsentOrganelle.request_consent()
       for write/restricted tools.
    2. ActionOrganelle.execute() runs the tool via ToolExecutor with
       safety-policy validation.
    3. An ActionRecord is produced for audit.
    4. ImmuneSystem records errors.

    Parameters
    ----------
    cell_id:
        Unique cell identifier (auto-generated if not provided).
    name:
        Display name.
    executor:
        Optional ToolExecutor (with registry + safety policy).
    approval_manager:
        Optional ApprovalManager for deterministic approvals.
    immune / energy_budget / morphogenesis:
        Colony subsystems (all optional).
    energy_priority:
        Priority for energy allocation.
    comm_bus:
        Optional CellCommunicationBus.
    """

    def __init__(
        self,
        cell_id: str | None = None,
        name: str = "motor",
        executor: Any | None = None,
        approval_manager: Any | None = None,
        immune: ImmuneSystem | None = None,
        energy_budget: EnergyBudget | None = None,
        morphogenesis: MorphogenesisEngine | None = None,
        energy_priority: int = 5,
        comm_bus: Any | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        cid = cell_id or f"motor_{uuid.uuid4().hex[:8]}"
        super().__init__(
            id=cid,
            name=name,
            kind=CellKind.LIMB.value,
            metadata=metadata or {},
        )

        self._action = ActionOrganelle(id=f"{cid}_action", name="action_organelle")
        if executor is not None:
            self._action.set_executor(executor)

        self._consent = ConsentOrganelle(
            id=f"{cid}_consent", name="consent_organelle"
        )
        if approval_manager is not None:
            self._consent.set_approval_manager(approval_manager)

        self._nucleus = MotorNucleusOrganelle(
            id=f"{cid}_nucleus",
            name="nucleus_organelle",
            metadata={
                "cell_id": cid,
                "cell_name": name,
                "cell_kind": CellKind.LIMB.value,
            },
        )
        self._comm = CommunicationOrganelle(id=f"{cid}_comm", name="comm_organelle")

        for org in (self._nucleus, self._action, self._consent, self._comm):
            self.add_organelle(org)

        self._immune = immune
        self._energy = energy_budget
        self._morphogenesis = morphogenesis
        self._energy_priority = energy_priority
        self._comm_bus = comm_bus

    # ------------------------------------------------------------------ properties
    @property
    def action(self) -> ActionOrganelle:
        return self._action

    @property
    def consent(self) -> ConsentOrganelle:
        return self._consent

    @property
    def nucleus(self) -> MotorNucleusOrganelle:
        return self._nucleus

    # ------------------------------------------------------------------ registration
    def register_with_colony(
        self,
        registry: CellRegistry | None = None,
        orchestrator: Any | None = None,
    ) -> None:
        """Register the cell with the colony registry / orchestrator."""
        if orchestrator is not None:
            orchestrator.register_cell(self)
            registry = getattr(orchestrator, "registry", None)
        if registry is not None:
            registry.register(self)
        if self._energy is not None:
            self._energy.register(self.id, priority=self._energy_priority)
        if self._comm_bus is not None:
            from elara.bio.cell import get_capabilities_for_cell_kind

            self._comm_bus.register_cell(
                self.id,
                get_capabilities_for_cell_kind(CellKind.LIMB),
            )

    def startup(self) -> None:
        """Activate + register (idempotent)."""
        if self.state is not CellState.ACTIVE:
            self.activate()
        self.register_with_colony()

    # ------------------------------------------------------------------ execute
    def execute_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        auto_consent: bool = False,
        user_response: str | None = None,
        approval: Any | None = None,
    ) -> ActionRecord:
        """Execute a tool with consent-gate enforcement.

        For controlled-write and restricted tools, a consent request is
        created.  If *auto_consent* is ``True`` the request is resolved
        with an approving user response; otherwise it waits for
        *user_response* or a pre-provided *approval* token.

        Read-only tools bypass the consent gate entirely.
        """
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot execute on a deceased cell")

        safety_class = self._action.classify_tool(tool_name)
        arguments = arguments or {}
        decision: dict[str, Any] | None = None

        # Request consent for write/restricted tools
        if safety_class in ("controlled_write", "restricted"):
            if auto_consent:
                decision = self._consent.request_consent(
                    tool_name=tool_name,
                    target=arguments.get("path", "<unknown>"),
                    user_response="approved",
                )
            elif user_response is not None:
                decision = self._consent.request_consent(
                    tool_name=tool_name,
                    target=arguments.get("path", "<unknown>"),
                    user_response=user_response,
                )
            elif approval is not None:
                # Caller provided an explicit approval token — use it directly
                pass
            else:
                # No consent provided — record the pending request and block
                decision = self._consent.request_consent(
                    tool_name=tool_name,
                    target=arguments.get("path", "<unknown>"),
                )
                if not decision.get("granted", False):
                    # Blocked — produce a rejection record
                    return ActionRecord(
                        action_id=f"act_{uuid.uuid4().hex[:12]}",
                        tool_name=tool_name,
                        arguments=arguments,
                        approval_decision=decision,
                        consented=False,
                        result_success=False,
                        result_output="",
                        result_error="Consent not granted for tool execution",
                        duration_ms=0,
                        energy_cost=0.0,
                        timestamp=time.time(),
                    )

        record = self._action.execute(
            tool_name=tool_name,
            arguments=arguments,
            approval=approval,
            decision=decision if safety_class in ("controlled_write", "restricted") else None,
        )

        # Record immune event on error
        if not record.result_success and self._immune is not None:
            self._immune.record_message(self.id, is_error=True)

        # Broadcast via comm bus
        if self._comm is not None:
            self._comm.outgoing.append({
                "to": "colony",
                "capability": "tool_result",
                "payload": {
                    "action_id": record.action_id,
                    "tool_name": record.tool_name,
                    "success": record.result_success,
                },
            })

        return record

    # ------------------------------------------------------------------ energy
    def request_energy(self, amount: float, timestamp: float | None = None) -> bool:
        if self._energy is None:
            return True
        return self._energy.allocate(self.id, amount, timestamp=timestamp)

    def release_energy(self, amount: float, timestamp: float | None = None) -> None:
        if self._energy is not None:
            self._energy.release(self.id, amount, timestamp=timestamp)

    def energy_pressure(self) -> float:
        return self._energy.pressure() if self._energy is not None else 0.0

    # ------------------------------------------------------------------ immune
    def report_anomaly(self, note: str, is_error: bool = True) -> None:
        if self._immune is None:
            return
        self._immune.record_message(self.id, is_error=is_error)

    def is_quarantined(self) -> bool:
        if self._immune is None:
            return False
        return self._immune.is_quarantined(self.id)

    # ------------------------------------------------------------------ morphogenesis
    def request_scaling(self, load: float) -> dict[str, Any]:
        """Ask the morphogenesis engine to scale for action workload."""
        if self._morphogenesis is None:
            return {"success": False, "error": "No morphogenesis engine configured"}
        t = self._morphogenesis._current_time + 1.0
        self._morphogenesis.record_load(
            timestamp=t, workload_profile={self.id: load}
        )
        decision = self._morphogenesis.decide_reconfiguration(timestamp=t)
        return {
            "success": True,
            "action": decision.action.name,
            "target": decision.target,
            "reason": decision.reason,
        }

    # ------------------------------------------------------------------ health
    def colony_report(self) -> dict[str, Any]:
        """Monitoring snapshot for the colony."""
        return {
            "cell_id": self.id,
            "kind": self.kind,
            "state": self.state.value,
            "health": self.health(),
            "available_tools": self._action.get_available_tools(),
            "action_history_count": len(self._action._records),
            "consent_decisions_count": len(self._consent._decisions),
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
        """Route motor actions; delegate everything else to parent."""
        if self._state is CellState.DECEASED:
            raise RuntimeError("Cannot process messages on a deceased cell")
        action = payload.get("action", "")

        if action == "identity":
            return [self._nucleus.process({"action": "identity"})]
        if action == "execute":
            rec = self.execute_tool(
                tool_name=payload.get("tool_name", ""),
                arguments=payload.get("arguments"),
                auto_consent=payload.get("auto_consent", False),
                user_response=payload.get("user_response"),
                approval=payload.get("approval"),
            )
            return [{
                "status": "ok" if rec.result_success else "error",
                "action_id": rec.action_id,
                "tool_name": rec.tool_name,
                "output": rec.result_output,
                "error": rec.result_error,
                "consented": rec.consented,
            }]
        if action == "classify":
            return [{
                "status": "ok",
                "class": self._action.classify_tool(payload.get("tool_name", "")),
            }]
        if action == "available_tools":
            return [{
                "status": "ok",
                "tools": self._action.get_available_tools(),
            }]
        if action == "action_history":
            return [{
                "status": "ok",
                "records": self._action.get_history(
                    tool_name=payload.get("tool_name"),
                    limit=payload.get("limit", 50),
                ),
            }]
        if action == "consent_history":
            return [{
                "status": "ok",
                "decisions": self._consent.get_consent_history(
                    limit=payload.get("limit", 50)
                ),
            }]
        if action == "report":
            return [self.colony_report()]
        return super().process_message(payload, organelle_kind)


# ===========================================================================
# Orchestrator integration
# ===========================================================================


def register_motor_with_orchestrator(
    orchestrator: Any,
    cell: MotorCell | None = None,
    executor: Any | None = None,
    approval_manager: Any | None = None,
    immune: ImmuneSystem | None = None,
    energy_budget: EnergyBudget | None = None,
    morphogenesis: MorphogenesisEngine | None = None,
) -> MotorCell:
    """Create (or accept) a MotorCell, activate it, and register it with
    the CellOrchestrator for capability-based routing.

    After this call, ``orchestrator.route_task("device_management", ...)``
    and ``route_task("tool_invocation", ...)`` resolve to the motor cell.

    Returns the registered, active cell.
    """
    if cell is None:
        cell = MotorCell(
            executor=executor,
            approval_manager=approval_manager,
            immune=immune,
            energy_budget=energy_budget,
            morphogenesis=morphogenesis,
        )
    if cell.state is not CellState.ACTIVE:
        cell.activate()
    orchestrator.register_cell(cell)
    registry = getattr(orchestrator, "registry", None)
    if registry is not None:
        registry.register(cell)
    if energy_budget is not None:
        energy_budget.register(cell.id, priority=cell._energy_priority)
    return cell


__all__ = [
    "MotorCell",
    "ActionOrganelle",
    "ConsentOrganelle",
    "MotorNucleusOrganelle",
    "ActionRecord",
    "register_motor_with_orchestrator",
]
