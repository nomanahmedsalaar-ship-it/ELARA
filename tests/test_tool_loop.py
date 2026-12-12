import asyncio

from elara.brain import (
    BrainProvider,
    BrainRequest,
    BrainResponse,
    ToolCallingLoop,
)
from elara.tools import (
    ToolDecisionService,
    ToolDecisionRunner,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
    OllamaDecisionAdapter,
)


class FakeBrain(BrainProvider):
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        if not self.responses:
            raise AssertionError("FakeBrain has no response left")

        return self.responses.pop(0)


def make_loop(responses, max_tool_calls=3):
    registry = ToolRegistry()

    from elara.tools.calculator import CalculatorTool

    registry.register(CalculatorTool())

    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
    )

    service = ToolDecisionService(
        adapter=OllamaDecisionAdapter(),
        runner=runner,
    )

    brain = FakeBrain(responses)

    loop = ToolCallingLoop(
        brain=brain,
        decision_service=service,
        max_tool_calls=max_tool_calls,
    )

    return loop, brain


def test_loop_returns_normal_response_without_tool_call():
    loop, brain = make_loop(
        [
            BrainResponse(
                content='{"action":"response"}',
                provider="test",
            )
        ]
    )

    result = loop.run(
        BrainRequest(message="Hello")
    )

    assert result.tool_calls == 0
    assert result.response.provider == "test"
    assert len(brain.requests) == 1


def test_loop_executes_tool_and_calls_brain_again():
    loop, brain = make_loop(
        [
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"25 * 4"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content='{"action":"response"}',
                provider="test",
            ),
        ]
    )

    result = loop.run(
        BrainRequest(message="Calculate 25 * 4")
    )

    assert result.tool_calls == 1
    assert len(brain.requests) == 2
    assert "Tool result:" in brain.requests[1].message
    assert "100" in brain.requests[1].message


def test_loop_stops_at_max_tool_calls():
    loop, brain = make_loop(
        [
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"1 + 1"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"2 + 2"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"3 + 3"}}'
                ),
                provider="test",
            ),
        ],
        max_tool_calls=2,
    )

    result = loop.run(
        BrainRequest(message="Keep calculating")
    )

    assert result.tool_calls == 2
    assert len(brain.requests) == 3


def test_loop_rejects_invalid_max_tool_calls():
    registry = ToolRegistry()

    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
    )

    service = ToolDecisionService(
        adapter=OllamaDecisionAdapter(),
        runner=runner,
    )

    brain = FakeBrain([])

    try:
        ToolCallingLoop(
            brain=brain,
            decision_service=service,
            max_tool_calls=0,
        )
    except ValueError as exc:
        assert str(exc) == "max_tool_calls must be at least 1"
    else:
        raise AssertionError("Expected ValueError")





def test_loop_passes_original_user_request_to_follow_up():
    loop, brain = make_loop(
        [
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"25 * 4"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content='{"action":"response"}',
                provider="test",
            ),
        ]
    )

    request = BrainRequest(
        message="Calculate 25 * 4"
    )

    result = loop.run(request)

    assert result.tool_calls == 1
    assert len(brain.requests) == 2
    assert "Calculate 25 * 4" in brain.requests[1].message
    assert "Tool result:" in brain.requests[1].message
    assert "100" in brain.requests[1].message

def test_loop_accepts_natural_language_final_response_after_tool():
    loop, brain = make_loop(
        [
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"25 * 4"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content="The final answer is 100.",
                provider="test",
            ),
        ]
    )

    result = loop.run(
        BrainRequest(message="Calculate 25 * 4")
    )

    assert result.tool_calls == 1
    assert result.response.content == "The final answer is 100."
    assert len(brain.requests) == 2

def test_loop_follow_up_requires_final_response_decision():
    loop, brain = make_loop(
        [
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"25 * 4"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content='{"action":"response","message":"100"}',
                provider="test",
            ),
        ]
    )

    result = loop.run(
        BrainRequest(message="Calculate 25 * 4")
    )

    assert result.tool_calls == 1
    assert len(brain.requests) == 2

    follow_up = brain.requests[1].message

    assert "Tool result:" in follow_up
    assert "100" in follow_up
    assert "final response decision" in follow_up.lower()


def test_async_loop_entry_point_preserves_tool_loop_behavior():
    loop, brain = make_loop(
        [
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"calculator",'
                    '"arguments":{"expression":"25 * 4"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content='{"action":"response","message":"100"}',
                provider="test",
            ),
        ]
    )

    result = asyncio.run(
        loop.run_async(BrainRequest(message="Calculate 25 * 4"))
    )

    assert result.tool_calls == 1
    assert result.response.content == '{"action":"response","message":"100"}'
    assert len(brain.requests) == 2
    assert "Tool result:" in brain.requests[1].message
    assert "100" in brain.requests[1].message
