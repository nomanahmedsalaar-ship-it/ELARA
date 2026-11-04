from elara.agents.agent import Agent
from elara.agents.context import AgentExecutionContext
from elara.agents.registry import AgentRegistry
from elara.agents.runtime import AgentRuntime
from elara.agents.router import AgentRouter
from elara.execution.goal import ExecutionGoal
from elara.execution.service import ExecutionResult
from elara.execution.planning_service import ExecutionPlanningService


class AgentOrchestrator:
    def __init__(
        self,
        registry: AgentRegistry,
        planning_service: ExecutionPlanningService,
        signal_bus=None,
        runtimes: dict[str, AgentRuntime] | None = None,
    ) -> None:
        self.registry = registry
        self.planning_service = planning_service
        self.signal_bus = signal_bus
        self.runtimes = runtimes if runtimes is not None else {}

    def select_agent(self, goal: ExecutionGoal) -> Agent:
        router = AgentRouter(self.registry.list())
        return router.select(goal)

    def build_agent_context(
        self,
        agent: Agent,
    ) -> AgentExecutionContext:
        return AgentExecutionContext(
            agent_name=agent.name,
            agent_role=agent.role,
            capabilities=agent.capabilities,
        )

    def _get_runtime(self, agent: Agent) -> AgentRuntime:
        key = agent.name.strip().lower()

        runtime = self.runtimes.get(key)

        if runtime is None or runtime.status.value in {"failed", "blocked"}:
            runtime = AgentRuntime(
                agent,
                signal_bus=self.signal_bus,
            )
            self.runtimes[key] = runtime

        return runtime

    def execute(self, goal: ExecutionGoal) -> ExecutionResult:
        agent = self.select_agent(goal)
        agent_context = self.build_agent_context(agent)

        runtime = self._get_runtime(agent)

        runtime.start()

        try:
            result = self.planning_service.execute(
                goal,
                agent_context=agent_context,
            )

            if hasattr(result, "state"):
                status = result.state.status.value

                if status == "completed":
                    runtime.complete("Agent execution completed")
                else:
                    runtime.fail(
                        f"Agent execution ended with status: {status}"
                    )
            else:
                runtime.complete("Agent execution completed")

            return result

        except Exception as exc:
            runtime.fail(str(exc))
            raise

