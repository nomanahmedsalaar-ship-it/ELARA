from dataclasses import dataclass, field
from typing import Any

from elara.agents.agent import Agent
from elara.agents.context import AgentExecutionContext
from elara.agents.orchestrator import AgentOrchestrator
from elara.agents.registry import AgentRegistry
from elara.agents.signal_bus import AgentSignalBus
from elara.execution.goal import ExecutionGoal
from elara.execution.service import ExecutionResult


@dataclass(frozen=True)
class Subtask:
    """A decomposed subtask for specialist agent execution."""
    id: str
    description: str
    assigned_agent: str
    dependencies: tuple[str, ...] = ()
    required_capabilities: tuple[str, ...] = ()
    status: str = "pending"
    result: str | None = None
    error: str | None = None


@dataclass
class SupervisorAgent:
    """Supervisor agent that decomposes goals and delegates to specialist agents."""

    name: str = "Supervisor"
    role: str = "Orchestrates multi-agent task execution"
    capabilities: tuple[str, ...] = ("planning", "delegation", "coordination", "verification")

    # Specialist agent registry
    _specialists: dict[str, Agent] = field(default_factory=dict)
    _subtasks: dict[str, Subtask] = field(default_factory=dict)
    _orchestrator: AgentOrchestrator | None = None
    _signal_bus: AgentSignalBus | None = None

    def register_specialist(self, agent: Agent) -> None:
        """Register a specialist agent for delegation."""
        self._specialists[agent.name] = agent

    def set_orchestrator(self, orchestrator: AgentOrchestrator) -> None:
        self._orchestrator = orchestrator

    def set_signal_bus(self, signal_bus: AgentSignalBus) -> None:
        self._signal_bus = signal_bus

    def decompose_goal(self, goal: ExecutionGoal) -> list[Subtask]:
        """Decompose a high-level goal into subtasks for specialist agents.

        This is a simplified rule-based decomposition. In production, this would
        use an LLM to intelligently decompose the goal based on agent capabilities.
        """
        goal_text = goal.description.lower()
        subtasks: list[Subtask] = []
        subtask_id = 0

        # Simple keyword-based decomposition
        if any(kw in goal_text for kw in ["file", "read", "write", "edit", "create", "delete", "move", "list", "search"]):
            subtask_id += 1
            subtasks.append(Subtask(
                id=f"subtask_{subtask_id}",
                description=f"File operations for: {goal.description}",
                assigned_agent="FileAgent",
                required_capabilities=("file_read", "file_write", "file_edit", "file_delete", "file_list", "file_search"),
            ))

        if any(kw in goal_text for kw in ["research", "search", "find", "lookup", "investigate"]):
            subtask_id += 1
            subtasks.append(Subtask(
                id=f"subtask_{subtask_id}",
                description=f"Research for: {goal.description}",
                assigned_agent="ResearchAgent",
                required_capabilities=("web_search", "web_extract", "browser"),
            ))

        if any(kw in goal_text for kw in ["code", "code", "implement", "function", "class", "script", "program", "debug", "refactor"]):
            subtask_id += 1
            subtasks.append(Subtask(
                id=f"subtask_{subtask_id}",
                description=f"Code operations for: {goal.description}",
                assigned_agent="CodeAgent",
                required_capabilities=("file_edit", "terminal", "file_read", "file_write"),
            ))

        if any(kw in goal_text for kw in ["terminal", "command", "run", "execute", "shell", "bash", "powershell"]):
            subtask_id += 1
            subtasks.append(Subtask(
                id=f"subtask_{subtask_id}",
                description=f"Terminal operations for: {goal.description}",
                assigned_agent="TerminalAgent",
                required_capabilities=("terminal", "command"),
            ))

        # Default: if no specific capability matched, assign to generalist
        if not subtasks:
            subtask_id += 1
            subtasks.append(Subtask(
                id=f"subtask_{subtask_id}",
                description=goal.description,
                assigned_agent="GeneralAgent",
                required_capabilities=(),
            ))

        self._subtasks = {st.id: st for st in subtasks}
        return subtasks

    def execute_plan(self, goal: ExecutionGoal) -> ExecutionResult:
        """Execute a decomposed plan by delegating subtasks to specialist agents."""
        if not self._orchestrator:
            raise RuntimeError("Orchestrator not set. Call set_orchestrator() first.")

        # Decompose the goal
        subtasks = self.decompose_goal(goal)

        if not subtasks:
            raise ValueError("No subtasks generated for goal")

        # Register any missing specialist agents
        for subtask in subtasks:
            if subtask.assigned_agent not in self._specialists:
                # Create a generic agent for this capability
                self._specialists[subtask.assigned_agent] = Agent(
                    name=subtask.assigned_agent,
                    role=f"Specialist for {subtask.assigned_agent.lower().replace('agent', '')} tasks",
                    capabilities=subtask.required_capabilities,
                )

        # Execute subtasks in order (simple sequential for now)
        results: list[str] = []
        for subtask in subtasks:
            # Update subtask status
            subtask.status = "running"

            # Notify via signal bus
            if self._signal_bus:
                self._signal_bus.send_message(
                    subtask.assigned_agent,
                    f"Subtask: {subtask.description}",
                    event_type="subtask.assigned",
                    severity="info",
                )

            # Create a goal for the specialist agent
            subtask_goal = ExecutionGoal(
                description=subtask.description,
                capabilities=subtask.required_capabilities,
            )

            # Execute via orchestrator (uses the specialist agent)
            specialist = self._specialists[subtask.assigned_agent]
            agent_context = self._orchestrator.build_agent_context(specialist)
            runtime = self._orchestrator._get_runtime(specialist)
            runtime.start()

            try:
                result = self._orchestrator.planning_service.execute(
                    subtask_goal,
                    agent_context=agent_context,
                )

                if hasattr(result, "state") and result.state.status.value == "completed":
                    subtask.status = "completed"
                    subtask.result = getattr(result.outcome, "error", None) or "Completed successfully"
                    results.append(f"[{subtask.assigned_agent}] {subtask.result}")

                    if self._signal_bus:
                        self._signal_bus.send_message(
                            subtask.assigned_agent,
                            f"Completed: {subtask.description}",
                            event_type="subtask.completed",
                            severity="info",
                        )
                    runtime.complete("Subtask completed")
                else:
                    error = getattr(result.outcome, "error", "Execution failed") if hasattr(result, "outcome") else "Unknown error"
                    subtask.status = "failed"
                    subtask.error = error
                    if self._signal_bus:
                        self._signal_bus.send_message(
                            subtask.assigned_agent,
                            f"Failed: {subtask.description} - {error}",
                            event_type="subtask.failed",
                            severity="red",
                        )
                    runtime.fail(error)
                    raise RuntimeError(f"Subtask {subtask.id} failed: {error}")

            except Exception as exc:
                subtask.status = "failed"
                subtask.error = str(exc)
                if self._signal_bus:
                    self._signal_bus.send_message(
                        subtask.assigned_agent,
                        f"Failed: {subtask.description} - {exc}",
                        event_type="subtask.failed",
                        severity="red",
                    )
                raise

        # All subtasks completed successfully
        return ExecutionResult(
            state=type("ExecutionState", (), {
                "status": type("ExecutionStatus", (), {"value": "completed"})(),
                "completed_steps": [st.id for st in subtasks],
                "error": None,
            })(),
            results=tuple(results),
            outcome=type("ExecutionOutcome", (), {
                "success": True,
                "error": None,
            })(),
        )

    def get_subtask_status(self, subtask_id: str) -> Subtask | None:
        return self._subtasks.get(subtask_id)

    def get_all_subtasks(self) -> list[Subtask]:
        return list(self._subtasks.values())
