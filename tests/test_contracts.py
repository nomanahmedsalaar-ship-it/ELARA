"""Tests for the structural contracts package (Phase 2)."""

import pytest

from elara.contracts import (
    IAgent,
    IAgentRegistry,
    IAgentRuntime,
    IApprovalManager,
    IExecutionBridge,
    IExecutionPlanner,
    IExecutionService,
    IModelRouter,
    IBrainProvider,
    IMemoryRetriever,
    IMemoryStore,
    IMemoryWriter,
    ITool,
    IToolExecutor,
    IToolRegistry,
    IToolSafetyPolicy,
    Interface,
    ToolCategory,
)
from elara.contracts.agent_contracts import AgentStatus
from elara.contracts.memory_contracts import MemoryLayer, MemoryPriority


def test_interface_is_marker_base():
    class Concrete(Interface):
        pass

    assert isinstance(Concrete(), Interface)


def test_abstract_contracts_cannot_be_instantiated():
    for contract in (
        IAgent,
        IAgentRegistry,
        IAgentRuntime,
        IApprovalManager,
        IExecutionBridge,
        IExecutionPlanner,
        IExecutionService,
        IModelRouter,
        IBrainProvider,
        IMemoryRetriever,
        IMemoryStore,
        IMemoryWriter,
        ITool,
        IToolExecutor,
        IToolRegistry,
        IToolSafetyPolicy,
    ):
        with pytest.raises(TypeError):
            contract()


def test_agent_contract_full_implementation():
    class CalcAgent(IAgent):
        @property
        def name(self) -> str:
            return "calculator"

        @property
        def role(self) -> str:
            return "Calculation"

        @property
        def capabilities(self) -> tuple[str, ...]:
            return ("calculate",)

        def capability_score(self, goal):
            return 1

        def can_handle(self, goal):
            return True

    agent = CalcAgent()
    assert agent.name == "calculator"
    assert agent.can_handle(goal="x") is True


def test_agent_contract_partial_implementation_fails():
    class IncompleteAgent(IAgent):
        @property
        def name(self) -> str:
            return "x"

    with pytest.raises(TypeError):
        IncompleteAgent()


def test_tool_contract_implementation():
    from elara.tools.base import ToolResult

    class AddOne(ITool):
        @property
        def name(self) -> str:
            return "add_one"

        @property
        def schema(self):
            return {"name": "add_one", "description": "adds one"}

        def execute(self, **kwargs):
            return ToolResult(success=True, output=str(kwargs["n"] + 1))

    tool = AddOne()
    result = tool.execute(n=1)
    assert result.success
    assert result.output == "2"


def test_tool_registry_contract_implementation():
    from elara.tools import CalculatorTool, ToolRegistry

    class RegistryAdapter(IToolRegistry):
        def __init__(self, inner):
            self._inner = inner

        def register(self, tool):
            self._inner.register(tool)

        def get(self, name):
            return self._inner.get(name)

        def list(self):
            return self._inner.list()

    adapter = RegistryAdapter(ToolRegistry())
    adapter.register(CalculatorTool())
    assert adapter.get("calculator") is not None
    assert len(adapter.list()) == 1


def test_safety_policy_contract_implementation():
    class FixedPolicy(IToolSafetyPolicy):
        def category(self, tool_name: str) -> str:
            return ToolCategory.READ_ONLY

        def requires_approval(self, tool_name: str) -> bool:
            return False

    policy = FixedPolicy()
    assert policy.category("calculator") == ToolCategory.READ_ONLY
    assert policy.requires_approval("calculator") is False


def test_tool_category_constants():
    assert ToolCategory.READ_ONLY == "READ_ONLY"
    assert ToolCategory.CONTROLLED_WRITE == "CONTROLLED_WRITE"
    assert ToolCategory.RESTRICTED == "RESTRICTED"


def test_memory_layer_and_priority_constants():
    assert MemoryLayer.WORKING == "working"
    assert MemoryLayer.EPISODIC == "episodic"
    assert MemoryLayer.SEMANTIC == "semantic"
    assert MemoryLayer.PROFILE == "profile"
    assert MemoryPriority.LOW == 0
    assert MemoryPriority.CRITICAL == 3


def test_agent_status_constants():
    assert AgentStatus.CREATED == "created"
    assert AgentStatus.RUNNING == "running"
    assert AgentStatus.FAILED == "failed"


def test_execution_planner_contract_implementation():
    class TrivialPlanner(IExecutionPlanner):
        def plan(self, goal, execution_feedback=None, agent_context=None):
            return goal

    planner = TrivialPlanner()
    assert planner.plan("goal-x") == "goal-x"


def test_execution_service_contract_implementation():
    class TrivialService(IExecutionService):
        def execute(self, plan, context=None, agent_context=None):
            return f"ran:{plan}"

    service = TrivialService()
    assert service.execute("p1") == "ran:p1"


def test_model_router_contract_implementation():
    class NoopRouter(IModelRouter):
        def register(self, name, provider):
            pass

        def generate(self, request, provider=None):
            return "response"

        def providers(self):
            return []

    router = NoopRouter()
    assert router.generate("req") == "response"
    assert router.providers() == []


def test_memory_store_contract_implementation():
    class DictMemoryStore(IMemoryStore):
        def __init__(self):
            self._items = []

        def save(self, memory):
            self._items.append(memory)

        def all(self):
            return list(self._items)

        def search(self, query):
            return [m for m in self._items if query in str(m)]

    store = DictMemoryStore()
    store.save("note-alpha")
    store.save("note-beta")
    assert len(store.all()) == 2
    assert store.search("alpha") == ["note-alpha"]
