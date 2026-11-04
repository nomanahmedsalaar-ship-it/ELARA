from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.brain.tool_loop import ToolCallingLoop
from elara.tools.decision_service import ToolDecisionService


class RecordingBrain(BrainProvider):
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def generate(self, request):
        self.requests.append(request)
        return self.responses.pop(0)


class FakeDecisionService(ToolDecisionService):
    def __init__(self, results):
        self.results = list(results)
        self.adapter = None

    def run_decision(self, decision):
        return self.results.pop(0)


def test_loop_preserves_original_request_context():
    from elara.tools.base import ToolResult

    brain = RecordingBrain([
        BrainResponse(
            content='{"action":"tool","tool":"calculator","arguments":{"expression":"2+2"}}',
            provider="test",
        ),
        BrainResponse(
            content='{"action":"response"}',
            provider="test",
        ),
    ])

    class Adapter:
        def parse(self, response):
            from elara.tools import ToolDecision
            if response.content == '{"action":"response"}':
                return ToolDecision(action="response")
            return ToolDecision(
                action="tool",
                tool_name="calculator",
                arguments={"expression": "2+2"},
            )

    service = FakeDecisionService([
        ToolResult(success=True, output="4", error=None),
    ])
    service.adapter = Adapter()

    loop = ToolCallingLoop(
        brain=brain,
        decision_service=service,
    )

    request = BrainRequest(
        message="Calculate 2+2",
        memory_context="- user likes concise answers",
        tool_context="- calculator: arithmetic",
        tool_protocol="Return valid JSON only.",
        identity_context="Name: ELARA",
        personality_context="Tone: calm",
        state_context="Online: True",
    )

    result = loop.run(request)

    assert result.tool_calls == 1

    follow_up = brain.requests[1]

    assert follow_up.memory_context == request.memory_context
    assert follow_up.tool_context == request.tool_context
    assert follow_up.tool_protocol.startswith(request.tool_protocol)

    assert follow_up.identity_context == request.identity_context
    assert follow_up.personality_context == request.personality_context
    assert follow_up.state_context == request.state_context

    assert "POST-TOOL RULE:" in follow_up.tool_protocol

def test_loop_does_not_repeat_same_failed_tool_operation():
    from elara.tools.base import ToolResult

    brain = RecordingBrain([
        BrainResponse(
            content=(
                '{"action":"tool","tool":"calculator",'
                '"arguments":{"expression":"bad"}}'
            ),
            provider="test",
        ),
        BrainResponse(
            content=(
                '{"action":"tool","tool":"calculator",'
                '"arguments":{"expression":"bad"}}'
            ),
            provider="test",
        ),
    ])

    class Adapter:
        def parse(self, response):
            from elara.tools import ToolDecision

            return ToolDecision(
                action="tool",
                tool_name="calculator",
                arguments={"expression": "bad"},
            )

    service = FakeDecisionService([
        ToolResult(
            success=False,
            output="",
            error="Invalid expression",
        ),
    ])
    service.adapter = Adapter()

    loop = ToolCallingLoop(
        brain=brain,
        decision_service=service,
        max_tool_calls=3,
    )

    result = loop.run(
        BrainRequest(message="Calculate something")
    )

    assert result.tool_calls == 1
    assert len(brain.requests) == 2


def test_loop_allows_recovery_with_different_tool_arguments():
    from elara.tools.base import ToolResult

    brain = RecordingBrain([
        BrainResponse(
            content=(
                '{"action":"tool","tool":"calculator",'
                '"arguments":{"expression":"bad"}}'
            ),
            provider="test",
        ),
        BrainResponse(
            content=(
                '{"action":"tool","tool":"calculator",'
                '"arguments":{"expression":"2+2"}}'
            ),
            provider="test",
        ),
        BrainResponse(
            content='{"action":"response"}',
            provider="test",
        ),
    ])

    class Adapter:
        def parse(self, response):
            from elara.tools import ToolDecision

            if response.content == '{"action":"response"}':
                return ToolDecision(action="response")

            if "2+2" in response.content:
                return ToolDecision(
                    action="tool",
                    tool_name="calculator",
                    arguments={"expression": "2+2"},
                )

            return ToolDecision(
                action="tool",
                tool_name="calculator",
                arguments={"expression": "bad"},
            )

    service = FakeDecisionService([
        ToolResult(
            success=False,
            output="",
            error="Invalid expression",
        ),
        ToolResult(
            success=True,
            output="4",
            error=None,
        ),
    ])
    service.adapter = Adapter()

    loop = ToolCallingLoop(
        brain=brain,
        decision_service=service,
        max_tool_calls=3,
    )

    result = loop.run(
        BrainRequest(message="Calculate 2+2")
    )

    assert result.tool_calls == 2
    assert len(brain.requests) == 3
