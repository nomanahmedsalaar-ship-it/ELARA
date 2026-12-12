from elara.bootstrap.manager import BootstrapManager
from elara.bootstrap.controller import BootstrapController
from elara.bootstrap.startup import BootstrapStartup
from pathlib import Path
from dataclasses import replace
from typing import Any, Callable

from elara.agents import Agent, AgentOrchestrator, AgentRegistry
from elara.agents.runtime import AgentRuntime
from elara.agents.signal_bus import AgentSignalBus
from elara.agents.health_monitor import AgentHealthMonitor
from elara.agents.server_monitor import ServerHealthMonitor
from elara.agents.monitoring import ElaraMonitoring
from elara.brain import BrainProvider, BrainRequest, BrainResponse, ToolCallingLoop
from elara.brain.response_normalizer import normalize_response
from elara.config import ElaraSettings
from elara.context import ContextEngine
from elara.execution import (
    BrainExecutionPlanner,
    ExecutionBridge,
    ExecutionGoal,
    ExecutionPlan,
    ExecutionPlanValidator,
    ExecutionPlanner,
    ExecutionReplanningService,
    ExecutionResult,
    ExecutionService,
    ExecutionPlanningService,
)
from elara.identity import ElaraIdentity
from elara.log import get_logger
from elara.memory import MemoryProfileService, MemoryRetriever, MemoryStore
from elara.memory.intent import MemoryIntentDetector
from elara.memory.recall import MemoryRecallIntentDetector
from elara.personality import ElaraPersonality
from elara.providers import AIProviderRouter, create_provider_router
from elara.state import StateManager
from elara.tools.file_read import FileReadTool
from elara.tools.file_edit import FileEditTool
from elara.tools.file_list import FileListTool
from elara.tools.file_search import FileSearchTool
from elara.tools.file_info import FileInfoTool
from elara.tools.file_delete import FileDeleteTool
from elara.tools.file_move import FileMoveTool
from elara.tools.file_write import FileWriteTool
from elara.tools.execute_code import ExecuteCodeTool
from elara.tools.patch import PatchTool
from elara.tools.browser import (
    BrowserNavigateTool,
    BrowserClickTool,
    BrowserTypeTool,
    BrowserScreenshotTool,
    BrowserExtractTool,
    BrowserScrollTool,
    BrowserBackTool,
    BrowserForwardTool,
    BrowserPressTool,
    BrowserGetImagesTool,
    BrowserVisionTool,
    BrowserConsoleTool,
    BrowserCDPTool,
    BrowserDialogTool,
    BrowserExecTool,
    BrowserVaultTool,
    BrowserSessionTool,
)
from elara.tools.web_extract import WebExtractTool
from elara.tools.web_search import WebSearchTool
from elara.tools.weather import WeatherTool
from elara.tools.vision import VisionTool
from elara.tools.text_to_speech import TTSTool
from elara.tools.stt import STTTool
from elara.tools import (
    CalculatorTool,
    TerminalTool,
    OllamaDecisionAdapter,
    ToolApproval,
    ToolCatalog,
    ToolDecision,
    ToolDecisionRunner,
    ToolDecisionService,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
    ToolResult,
    ToolProtocol,
    SkillsListTool,
    SkillViewTool,
    SkillManageTool,
    SessionSearchTool,
    SessionManageTool,
    ProcessManageTool,
    TodoListTool,
    CronjobManageTool,
    ComputerUseTool,
    ManageConnectionsTool,
    DelegateTaskTool,
    ClarifyTool,
    ToolSearchTool,
    ToolDescribeTool,
    ToolCallTool,
)
from elara.core.task_router import TaskRouter
from elara.tools.approval_manager import ApprovalManager
from elara.events import EventBus, get_event_bus


class ElaraCore:
    def __init__(
        self,
        identity: ElaraIdentity | None = None,
        personality: ElaraPersonality | None = None,
        settings: ElaraSettings | None = None,
        state_manager: StateManager | None = None,
        brain: BrainProvider | None = None,
        provider_router: AIProviderRouter | None = None,
        memory: MemoryStore | None = None,
        memory_retriever: MemoryRetriever | None = None,
        memory_path: str | Path | None = None,
        tool_registry: ToolRegistry | None = None,
        tool_decision_service: ToolDecisionService | None = None,
        tool_loop: ToolCallingLoop | None = None,
        execution_service: ExecutionService | None = None,
        execution_planner: ExecutionPlanner | None = None,
        max_replan_attempts: int = 0,
        agent_registry: AgentRegistry | None = None,
        bootstrap_startup: BootstrapStartup | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self.identity = identity or ElaraIdentity()
        self.personality = personality or ElaraPersonality()
        self.settings = settings or ElaraSettings.from_environment()
        self.state_manager = state_manager or StateManager()
        self.context_engine = ContextEngine()
        # User cores receive a dedicated bus; legacy/system cores retain the
        # process-wide bus unless a scoped bus is explicitly injected.
        self.event_bus = event_bus if event_bus is not None else get_event_bus()

        self.brain = brain
        self.provider_router = (
            provider_router
            or create_provider_router(self.settings)
        )

        if brain is not None:
            provider_name = (
                brain.__class__.__name__
                .removesuffix("Provider")
                .strip()
                .lower()
            )

            if not provider_name:
                raise ValueError("Unable to determine brain provider name")

            self.provider_router.register(provider_name, brain)

        if self.provider_router.providers():
            if self.settings.default_provider in self.provider_router.providers():
                self.provider_router.set_default(self.settings.default_provider)
            elif not self.provider_router.default_provider:
                self.provider_router.set_default(
                    self.provider_router.providers()[0]
                )

        self.memory = memory or MemoryStore(
            path=memory_path or self.settings.memory_path
        )
        # Authenticated API cores set this callback to the account's persisted
        # USER_APPROVED consent. Standalone/local cores retain legacy behavior.
        self.memory_consent_checker: Callable[[], bool] | None = None
        self.require_memory_consent = False

        self.memory_retriever = memory_retriever or MemoryRetriever(self.memory)

        from elara.memory.writer import MemoryWriter

        self.memory_writer = MemoryWriter(self.memory)
        self.memory_profile_service = MemoryProfileService(self.memory)

        self.memory_intent_detector = MemoryIntentDetector()
        self.memory_recall_detector = MemoryRecallIntentDetector()

        from elara.memory.query_intent import MemoryQueryIntentDetector

        self.memory_query_intent_detector = MemoryQueryIntentDetector()

        self.tool_registry = (
            tool_registry or self._create_default_tool_registry()
        )

        self.tool_catalog = ToolCatalog(self.tool_registry)
        self.tool_protocol = ToolProtocol()
        self.tool_executor = ToolExecutor(self.tool_registry)

        self.approval_manager = ApprovalManager()
        self.execution_bridge = ExecutionBridge(
            self.tool_executor,
            approval_manager=self.approval_manager,
        )

        if execution_planner is not None:
            self.execution_planner = execution_planner
        elif self.brain is not None or self.provider_router.default_provider:
            self.execution_planner = BrainExecutionPlanner(
                brain=self.brain or self.provider_router,
                tool_catalog=self.tool_catalog,
            )
        else:
            self.execution_planner = None

        if execution_service is not None:
            self.execution_service = execution_service
        else:
            replanning_service = None

            if self.execution_planner is not None:
                replanning_service = ExecutionReplanningService(
                    planner=self.execution_planner,
                    validator=ExecutionPlanValidator(),
                )

            self.execution_service = ExecutionService(
                bridge=self.execution_bridge,
                replanning_service=replanning_service,
                max_replan_attempts=max_replan_attempts,
            )

        self.execution_planning_service = None

        if self.execution_planner is not None:
            self.execution_planning_service = ExecutionPlanningService(
                planner=self.execution_planner,
                validator=ExecutionPlanValidator(),
                execution_service=self.execution_service,
            )

        self.agent_registry = (
            agent_registry or self._create_default_agent_registry()
        )

        # Wire up delegate_task tool with agent registry and planning service
        delegate_tool = self.tool_registry.get("delegate_task")
        if isinstance(delegate_tool, DelegateTaskTool):
            delegate_tool.set_agent_registry(self.agent_registry)
            if self.execution_planning_service:
                delegate_tool.set_planning_service(self.execution_planning_service)

        self.agent_orchestrator = None
        self.agent_signal_bus = AgentSignalBus()

        from elara.agents.receiver import MainSignalReceiver

        self.main_signal_receiver = MainSignalReceiver()
        self.agent_signal_bus.subscribe(
            self.main_signal_receiver.receive
        )

        self.agent_health_monitor = AgentHealthMonitor()
        self.agent_health_monitor.attach(self.agent_signal_bus)

        self.server_health_monitor = ServerHealthMonitor()

        self.monitoring = ElaraMonitoring(
            agent=self.agent_health_monitor,
            server=self.server_health_monitor,
        )

        self.agent_runtimes = {
            agent.name: AgentRuntime(
                agent=agent,
                signal_bus=self.agent_signal_bus,
            )
            for agent in self.agent_registry.list()
        }

        if self.execution_planning_service is not None:
            self.agent_orchestrator = AgentOrchestrator(
                registry=self.agent_registry,
                planning_service=self.execution_planning_service,
                signal_bus=self.agent_signal_bus,
                runtimes=self.agent_runtimes,
            )

        self.tool_decision_validator = ToolDecisionValidator(
            self.tool_registry
        )

        self.tool_decision_runner = ToolDecisionRunner(
            validator=self.tool_decision_validator,
            executor=self.tool_executor,
        )

        self.tool_decision_service = (
            tool_decision_service
            or ToolDecisionService(
                adapter=OllamaDecisionAdapter(),
                runner=self.tool_decision_runner,
            )
        )

        if self.brain is not None or self.provider_router.default_provider:
            self.tool_loop = tool_loop or ToolCallingLoop(
                brain=self._brain_generator(),
                decision_service=self.tool_decision_service,
                max_tool_calls=5,
            )
        else:
            self.tool_loop = None
        self.task_router = TaskRouter()

        self.bootstrap_startup = (
            bootstrap_startup
            or BootstrapStartup(
                manager=BootstrapManager(
                    controller=BootstrapController(
                        ollama_url=self.settings.ollama_url,
                    )
                )
            )
        )

        self.logger = get_logger

        self.logger = get_logger("elara.core")

    def _brain_generator(self) -> BrainProvider:
        """Return the :class:`BrainProvider` this core uses for natural-language requests.

        An injected :attr:`brain` wins over the configured router so the caller's
        provider is always the one exercised end-to-end. Otherwise the default
        provider router is returned.
        """
        if self.brain is not None:
            return self.brain
        return self.provider_router

    @staticmethod
    def _build_tool_context(
        tools: list[dict[str, Any]],
    ) -> str:
        lines: list[str] = []

        # Keep the context bounded while exposing each selected tool's purpose
        # and parameter contract so the model can form valid tool calls.
        for tool in tools[:10]:
            lines.append(f"- {tool['name']}: {tool.get('description', '')}")
            for parameter in tool.get("parameters", []):
                required = "required" if parameter.get("required") else "optional"
                lines.append(
                    f"  - {parameter.get('name', 'argument')} "
                    f"({parameter.get('type', 'any')}, {required}): "
                    f"{parameter.get('description', '')}"
                )

        return "\n".join(lines)

    @staticmethod
    def _create_default_tool_registry() -> ToolRegistry:
        registry = ToolRegistry()
        registry.register(CalculatorTool())
        registry.register(TerminalTool())
        registry.register(FileReadTool(workspace=Path.cwd()))
        registry.register(FileEditTool(workspace=Path.cwd()))
        registry.register(FileListTool(workspace=Path.cwd()))
        registry.register(FileSearchTool(workspace=Path.cwd()))
        registry.register(FileInfoTool(workspace=Path.cwd()))
        registry.register(FileDeleteTool(workspace=Path.cwd()))
        registry.register(FileMoveTool(workspace=Path.cwd()))
        registry.register(FileWriteTool(workspace=Path.cwd()))
        registry.register(ExecuteCodeTool(workspace=Path.cwd()))
        registry.register(PatchTool(workspace=Path.cwd()))
        registry.register(WebSearchTool())
        registry.register(WebExtractTool())
        registry.register(WeatherTool())
        registry.register(VisionTool())
        registry.register(TTSTool())
        registry.register(STTTool())
        registry.register(BrowserNavigateTool())
        registry.register(BrowserClickTool())
        registry.register(BrowserTypeTool())
        registry.register(BrowserScreenshotTool())
        registry.register(BrowserExtractTool())
        registry.register(BrowserScrollTool())
        registry.register(BrowserBackTool())
        registry.register(BrowserForwardTool())
        registry.register(BrowserPressTool())
        registry.register(BrowserGetImagesTool())
        registry.register(BrowserVisionTool())
        registry.register(BrowserConsoleTool())
        registry.register(BrowserCDPTool())
        registry.register(BrowserDialogTool())
        registry.register(BrowserExecTool())
        registry.register(BrowserVaultTool())
        registry.register(BrowserSessionTool())
        registry.register(ProcessManageTool(workspace=Path.cwd()))
        registry.register(TodoListTool(workspace=Path.cwd()))
        registry.register(CronjobManageTool(workspace=Path.cwd()))
        registry.register(ComputerUseTool(workspace=Path.cwd()))
        registry.register(ManageConnectionsTool(workspace=Path.cwd()))
        registry.register(DelegateTaskTool(workspace=Path.cwd()))
        registry.register(ClarifyTool(workspace=Path.cwd()))
        registry.register(SkillsListTool())
        registry.register(SkillViewTool())
        registry.register(SkillManageTool())
        registry.register(SessionSearchTool())
        registry.register(SessionManageTool())
        registry.register(ToolSearchTool())
        registry.register(ToolDescribeTool())
        registry.register(ToolCallTool())
        return registry

    @staticmethod
    def _create_default_agent_registry() -> AgentRegistry:
        registry = AgentRegistry()

        registry.register(
            Agent(
                name="calculator",
                role="Calculation specialist",
                capabilities=("calculate",),
            )
        )

        registry.register(
            Agent(
                name="computer",
                role="Computer and system operations specialist",
                capabilities=(
                    "terminal",
                    "computer",
                    "system",
                      "file_read",
                      "file_edit",
                  ),
            )
        )

        return registry

    @property
    def online(self) -> bool:
        return self.state_manager.state.online

    def start(self) -> None:
        if self.online:
            self.logger.warning("ELARA is already online")
            return

        self.logger.info("ELARA INITIALIZING...")

        startup = self.bootstrap_startup.start(
            device_name="ELARA PC",
            device_type="pc",
            install_model=False,
        )

        if not startup.ready:
            self.logger.error("ELARA bootstrap is not ready")
            return
        self.logger.info("Identity loaded: %s", self.identity.name)
        self.logger.info("Creator: %s", self.identity.creator)
        self.logger.info("Role: %s", self.identity.role)
        self.logger.info("Environment: %s", self.settings.environment)

        self.state_manager.set_online()
        self.logger.info("State: ONLINE")
        self.logger.info("ELARA ONLINE")

    def stop(self) -> None:
        if not self.online:
            self.logger.warning("ELARA is already offline")
            return

        self.state_manager.set_offline()
        self.logger.info("ELARA OFFLINE")

    def _memory_access_allowed(self, authenticated_user_id: str | None) -> bool:
        """Fail closed for authenticated memory unless that account opted in."""
        if not self.require_memory_consent:
            return True
        if not authenticated_user_id:
            return False
        if self.memory_consent_checker is None:
            return False
        try:
            return bool(self.memory_consent_checker())
        except Exception:
            self.logger.exception("Unable to verify account memory consent")
            return False

    def remember(
        self,
        content: str,
        memory_type: str = "long_term",
        category: str = "profile",
        source: str = "conversation",
        provenance: str = "explicit_user_statement",
        authenticated_user_id: str | None = None,
    ) -> bool:
        if not self._memory_access_allowed(authenticated_user_id):
            return False
        self.memory_writer.save(
            content=content,
            memory_type=memory_type,
            category=category,
            source=source,
            provenance=provenance,
        )

        self.logger.info(
            "Memory saved: type=%s category=%s",
            memory_type,
            category,
        )
        return True

    def auto_remember(self, user_msg: str, assistant_reply: str = "") -> None:
        """Best-effort extraction of simple facts from a conversation turn.

        Captures name introductions and explicit preferences so future
        messages can recall them without the user saying "remember".
        """
        import re

        name_match = re.search(
            r"(?:my name is|i am|i'm|mera naam|main hoon)\s+([A-Za-z][A-Za-z.\-]+)",
            user_msg,
            re.I,
        )
        if name_match:
            name = name_match.group(1)
            # Skip generic words that are not real names
            if name.lower() not in {"a", "the", "fine", "good", "sorry", "elara"}:
                self.remember(f"User's name is {name}", category="profile", provenance="inferred_from_user_message")
                return

        pref_match = re.search(
            r"i (?:like|prefer|enjoy|want|love)\s+([^.,!\n]{2,40})",
            user_msg,
            re.I,
        )
        if pref_match:
            pref = pref_match.group(1).strip()
            self.remember(f"User preference: {pref}", category="preferences", provenance="inferred_from_user_message")
            return

    def list_tools(self) -> list[dict[str, Any]]:
        return self.tool_catalog.describe()

    def execute_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        approval_token: ToolApproval | None = None,
    ) -> ToolResult:
        """Execute a single registered tool through the safe core API.

        Controlled and restricted actions remain blocked here until the
        Guardian-backed signed human-approval protocol is integrated. Legacy
        ApprovalManager text tokens are not accepted as authorization.
        """
        self.logger.info("Executing tool: %s", tool_name)

        safety_policy = self.tool_executor.safety_policy
        if tool_name in (
            safety_policy.CONTROLLED_WRITE_TOOLS | safety_policy.RESTRICTED_TOOLS
        ):
            return ToolResult(
                success=False,
                output="",
                error=(
                    "CONTROLLED_ACTION_BLOCKED: Guardian-backed human approval "
                    "is not available; no controlled action was executed."
                ),
            )

        return self.tool_executor.execute(
            tool_name=tool_name,
            arguments=arguments,
            approval=None,
        )

    def execute_goal(
        self,
        goal: ExecutionGoal,
    ) -> ExecutionResult:
        if self.execution_planning_service is None:
            raise RuntimeError("No execution planner configured")

        self.logger.info(
            "Planning execution goal: %s",
            goal.description,
        )

        return self.execution_planning_service.execute(goal)

    def execute_plan(
        self,
        plan: ExecutionPlan,
    ) -> ExecutionResult:
        self.logger.info(
            "Executing plan: goal=%s",
            plan.goal.description,
        )

        return self.execution_service.execute(plan)

    def run_tool_decision(
        self,
        decision: ToolDecision,
    ) -> ToolResult | None:
        self.logger.info(
            "Running tool decision: action=%s tool=%s",
            decision.action,
            decision.tool_name,
        )

        return self.tool_decision_service.run_decision(decision)

    def handle_brain_response(
        self,
        response: BrainResponse,
    ) -> ToolResult | None:
        self.logger.info(
            "Handling brain response from provider=%s",
            response.provider,
        )

        return self.tool_decision_service.handle(response)

    def _execution_response(
        self,
        result: ExecutionResult,
    ) -> BrainResponse:
        if result.outcome.success:
            if result.results:
                outputs = [
                    result_item.output
                    for result_item in result.results
                    if result_item.success and result_item.output
                ]

                content = "\n".join(outputs)

                if not content:
                    content = "Execution completed successfully."
            else:
                content = "Execution completed successfully."
        else:
            error = result.outcome.error or "Execution failed."
            content = f"Execution failed: {error}"

        return BrainResponse(
            content=content,
            provider="execution",
        )

    def process(
        self,
        message: str,
        task_type: str = "normal_chat",
        capabilities: tuple[str, ...] = (),
        conversation_history: list[tuple[str, str]] | None = None,
        authenticated_user_id: str | None = None,
        authenticated_session_id: str | None = None,
    ) -> BrainResponse:
        if not message.strip():
            raise ValueError("Message cannot be empty")

        if self.brain is None and not self.provider_router.default_provider:
            raise RuntimeError("No brain provider configured")

        route = self.task_router.route(
            message=message,
            task_type=task_type,
            capabilities=capabilities,
        )

        if route.goal is not None:
            if self.agent_orchestrator is None:
                raise RuntimeError("No agent orchestrator configured")

            self.logger.info(
                "Routing task to agent orchestrator: %s",
                route.goal.description,
            )

            result = self.agent_orchestrator.execute(route.goal)

            return self._execution_response(result)

        memory_access_allowed = self._memory_access_allowed(authenticated_user_id)
        memory_intent = self.memory_intent_detector.detect(message)

        if memory_intent is not None:
            if not memory_access_allowed:
                return BrainResponse(
                    content=(
                        "Saved memory is currently disabled. Enable the "
                        "User-approved memory setting before asking ELARA to remember this."
                    ),
                    provider="memory",
                )
            self.remember(
                memory_intent.content,
                memory_type=memory_intent.memory_type,
                category=memory_intent.category,
                authenticated_user_id=authenticated_user_id,
            )

            request = self.context_engine.build_request(
                message=message,
                task_type=task_type,
                memory_context=f"- {memory_intent.content}",
                tool_context="",
                tool_protocol=(
                    "MEMORY CONFIRMATION RULE:\n"
                    "- The user has explicitly asked ELARA to remember something.\n"
                    "- The memory has already been saved successfully.\n"
                    "- Do not call any tool.\n"
                    '- Return only a final response decision using exactly this JSON shape: '
                    '{"action":"response","message":"YOUR_FINAL_ANSWER"}'
                ),
                identity=self.identity,
                personality=self.personality,
                state=self.state_manager.state,
            )

            response = self.brain.generate(request) if self.brain is not None else self.provider_router.generate(request)

            return normalize_response(response)

        recall_intent = self.memory_recall_detector.detect(message)

        if recall_intent is not None:
            if not memory_access_allowed:
                return BrainResponse(
                    content="Saved memory is disabled for this account. No personal memory was accessed.",
                    provider="memory",
                )
            if recall_intent.kind.startswith("fact:"):
                keyword = recall_intent.kind.split(":", 1)[1]
                results = self.memory_retriever.search(keyword)
                if results:
                    # Deduplicate
                    seen = set()
                    facts = []
                    for r in results:
                        content = r.content.strip()
                        if content not in seen:
                            seen.add(content)
                            facts.append(content)
                    if "name" in keyword.lower():
                        import re
                        # Find the name from the first matching fact
                        name = None
                        for fact in facts:
                            m = re.search(r"(?:name is|naam|User's name is|User preference: name is)\s+([A-Za-z.\-]+)", fact, re.I)
                            if m:
                                name = m.group(1).strip(". ,")
                                break
                        if name:
                            return BrainResponse(content=f"Aapka naam {name} hai.", provider="memory")
                        return BrainResponse(content=f"Mujhe yaad hai: {facts[0]}", provider="memory")
                    if "favorite programming language" in keyword.lower():
                        import re
                        for fact in facts:
                            match = re.search(
                                r"favorite programming language is\\s+([^.!?\\n]+)",
                                fact,
                                re.I,
                            )
                            if match:
                                return BrainResponse(
                                    content=match.group(1).strip(),
                                    provider="memory",
                                )
                    fact_text = "\n".join(facts)
                    return BrainResponse(content=fact_text, provider="memory")
                return BrainResponse(content="I don't remember that yet. Tell me and I'll save it.", provider="memory")
            profile_context = self.memory_profile_service.recall()

            return BrainResponse(
                content=profile_context,
                provider="memory",
            )

        query_intent = self.memory_query_intent_detector.detect(message)

        if not memory_access_allowed:
            memories = []
        elif query_intent is not None:
            memories = self.memory_retriever.search_by_intent(query_intent)
        else:
            memories = self.memory_retriever.search(message)

        memory_context = "\n".join(
            f"- {memory.content}"
            for memory in memories
        )

        # Build conversation history from caller (webhook maintains per-chat history)
        conversation_history = conversation_history or []

        tool_context = self._build_tool_context(
            self.tool_catalog.describe()
        )

        tool_protocol = self.tool_protocol.build(tool_context)

        request = self.context_engine.build_request(
            message=message,
            task_type=task_type,
            memory_context=memory_context,
            tool_context=tool_context,
            tool_protocol=tool_protocol,
            identity=self.identity,
            personality=self.personality,
            state=self.state_manager.state,
            conversation_history=conversation_history,
        )
        request = replace(
            request,
            authenticated_user_id=authenticated_user_id,
            authenticated_session_id=authenticated_session_id,
        )

        self.logger.info(
            "Processing message with %d relevant memories and %d available tools",
            len(memories),
            len(self.tool_catalog.schemas()),
        )

        if self.tool_loop is not None:
            self.logger.info("Tool loop running...")
            loop_result = self.tool_loop.run(request)
            self.logger.info("Tool loop completed with %d tool calls", loop_result.tool_calls)
            return normalize_response(loop_result.response)

        self.logger.info("No tool loop, using direct generation")

        if self.brain is not None:
            response = self.brain.generate(request)
            return normalize_response(response)

        return self.provider_router.generate(request)
