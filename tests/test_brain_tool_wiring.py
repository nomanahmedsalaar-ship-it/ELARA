"""End-to-end tests for the brain -> tool executor -> NL response wiring.

These tests prove the core loop actually executes tools through the real
:class:`ToolExecutor` and reasons over the results before answering in
natural language.
"""

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.brain.tool_loop import ToolCallingLoop
from elara.core import ElaraCore
from elara.config import ElaraSettings
from elara.providers import AIProviderRouter
from elara.tools import (
    Tool,
    ToolDecisionRunner,
    ToolDecisionService,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
)
from elara.tools.base import ToolResult
from elara.tools.ollama_decision import OllamaDecisionAdapter
from elara.tools.schema import ToolParameter, ToolSchema


class WeatherTool(Tool):
    """Deterministic weather tool used to prove the executor wiring."""

    name = "weather"
    description = "Returns the weather for a city."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="city",
                    type="string",
                    description="City to look up",
                    required=True,
                ),
                ToolParameter(
                    name="unit",
                    type="string",
                    description="Temperature unit (celsius or fahrenheit)",
                    required=False,
                ),
            ),
        )

    def execute(self, city: str = "", unit: str = "celsius", **_kwargs: object) -> ToolResult:
        return ToolResult(success=True, output=f"{city}: 18C, partly cloudy")


class RecordingWeatherBrain(BrainProvider):
    """Stub brain that first asks for the weather, then answers in NL."""

    def __init__(self) -> None:
        self.requests: list[BrainRequest] = []
        self._responses = [
            BrainResponse(
                content=(
                    '{"action":"tool","tool":"weather",'
                    '"arguments":{"city":"London","unit":"celsius"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content=(
                    '{"action":"response",'
                    '"message":"London will be 18C and partly cloudy."}'
                ),
                provider="test",
            ),
        ]

    def generate(self, request: BrainRequest) -> BrainResponse:
        self.requests.append(request)
        return self._responses.pop(0)


def test_weather_flow_wires_brain_to_tool_executor():
    registry = ToolRegistry()
    registry.register(WeatherTool())

    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
    )
    service = ToolDecisionService(
        adapter=OllamaDecisionAdapter(),
        runner=runner,
    )

    brain = RecordingWeatherBrain()
    loop = ToolCallingLoop(brain=brain, decision_service=service)

    result = loop.run(BrainRequest(message="What's the weather in London?"))

    # The real executor ran the weather tool exactly once.
    assert result.tool_calls == 1
    assert len(brain.requests) == 2

    # The follow-up explicitly hands the brain the tool result to reason over.
    follow_up = brain.requests[1]
    assert "Tool result:" in follow_up.message
    assert "18C" in follow_up.message

    assert result.response.provider == "test"
    assert result.response.content == (
        '{"action":"response","message":"London will be 18C and partly cloudy."}'
    )


class RaisingTool(Tool):
    """Deterministic failing tool used to test failure handling."""

    name = "raise"
    description = "Always fails with a simulated network error."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(name=self.name, description=self.description)

    def execute(self, **_kwargs: object) -> ToolResult:
        return ToolResult(success=False, output="", error="simulated network error")


class ReasoningFailureBrain(BrainProvider):
    """Stub brain that turns a tool failure into an honest NL answer."""

    def __init__(self) -> None:
        self.requests: list[BrainRequest] = []
        self._responses = [
            BrainResponse(
                content='{"action":"tool","tool":"raise","arguments":{}}',
                provider="test",
            ),
            BrainResponse(
                content=(
                    '{"action":"response",'
                    '"message":"The weather tool failed with a simulated '
                    'network error; I will not guess the forecast."}'
                ),
                provider="test",
            ),
        ]

    def generate(self, request: BrainRequest) -> BrainResponse:
        self.requests.append(request)
        return self._responses.pop(0)


def test_tool_loop_forwards_authenticated_user_and_session_to_runner():
    class RecordingRunner(ToolDecisionRunner):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.identity_calls = []

        def run(self, decision, user_id=None, session_id=None):
            self.identity_calls.append((user_id, session_id))
            return super().run(decision, user_id=user_id, session_id=session_id)

    registry = ToolRegistry()
    registry.register(WeatherTool())
    runner = RecordingRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
    )
    service = ToolDecisionService(adapter=OllamaDecisionAdapter(), runner=runner)
    brain = RecordingWeatherBrain()
    loop = ToolCallingLoop(brain=brain, decision_service=service)

    request = BrainRequest(
        message="What's the weather in London?",
        authenticated_user_id="user-123",
        authenticated_session_id="conversation-456",
    )
    loop.run(request)

    assert runner.identity_calls == [("user-123", "conversation-456")]
    assert brain.requests[1].authenticated_user_id == "user-123"
    assert brain.requests[1].authenticated_session_id == "conversation-456"


def test_failing_tool_produces_nl_reasoning():
    registry = ToolRegistry()
    registry.register(RaisingTool())

    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
    )
    service = ToolDecisionService(
        adapter=OllamaDecisionAdapter(),
        runner=runner,
    )

    brain = ReasoningFailureBrain()
    loop = ToolCallingLoop(brain=brain, decision_service=service, max_tool_calls=2)

    result = loop.run(BrainRequest(message="What's the weather in London?"))

    assert result.tool_calls == 1
    assert len(brain.requests) == 2
    assert result.response.content == (
        '{"action":"response","message":"The weather tool failed with a '
        'simulated network error; I will not guess the forecast."}'
    )


def test_core_process_weather_wires_brain_loop_to_executor(tmp_path):
    registry = ToolRegistry()
    registry.register(WeatherTool())

    brain = RecordingWeatherBrain()
    router = AIProviderRouter(providers={"weather": brain}, default_provider="weather")

    core = ElaraCore(
        settings=ElaraSettings(default_provider="weather"),
        provider_router=router,
        memory_path=tmp_path / "memory.json",
        tool_registry=registry,
    )

    response = core.process("What's the weather in London?")

    # Normalized NL answer produced after one real tool execution.
    assert response.provider == "test"
    assert response.content == "London will be 18C and partly cloudy."
    assert len(brain.requests) == 2
