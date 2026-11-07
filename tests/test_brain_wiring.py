import time

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.core import ElaraCore


class SimpleResponseBrain(BrainProvider):
    """Returns the same final text response for every prompt."""

    def __init__(self, content: str) -> None:
        super().__init__()
        self._content = content

    def generate(self, request: BrainRequest) -> BrainResponse:
        del request  # unused for this stub
        return BrainResponse(content=self._content, provider="test")


def _brain_wired_core(tmp_path, brain_under_test: BrainProvider):
    return ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain_under_test,
    )


class RecordingBrain(BrainProvider):
    """Stub provider that logs requests and returns a canned response."""

    def __init__(self, *responses: BrainResponse) -> None:
        super().__init__()
        self.responses = list(responses)
        self.requests = []

    def generate(self, request: BrainResponse) -> BrainResponse:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("Stub provider received an unexpected extra request")
        return self.responses.pop(0)


def test_simple_query_returns_final_natural_language_response(tmp_path):
    core = _brain_wired_core(
        tmp_path,
        SimpleResponseBrain("The sum is 21."),
    )

    response = core.process("What is 15 + 6?")

    assert response.provider == "test"
    assert response.content == "The sum is 21."
    assert '"action"' not in response.content


def test_tool_chain_executes_multiple_tools(tmp_path):
    responses = [
        BrainResponse(
            content=(
                '{"action":"tool","tool":"calculator",'
                '"arguments":{"expression":"5 * 6"}}'
            ),
            provider="test",
        ),
        BrainResponse(
            content=(
                '{"action":"tool","tool":"calculator",'
                '"arguments":{"expression":"10 + 30"}}'
            ),
            provider="test",
        ),
        BrainResponse(
            content='{"action":"response","message":"The chained answer is 40."}',
            provider="test",
        ),
    ]

    brain = RecordingBrain(*responses)
    core = _brain_wired_core(tmp_path, brain)

    response = core.process("Chain two calculator calls")

    assert response.provider == "test"
    assert response.content == "The chained answer is 40."
    assert len(brain.requests) == 3
    assert "Tool result:" in brain.requests[1].message
    assert "Tool result:" in brain.requests[2].message
    assert "output=30" in brain.requests[1].message


def test_error_recovery_stops_after_final_response(tmp_path):
    responses = [
        BrainResponse(
            content=(
                '{"action":"tool","tool":"calculator",'
                '"arguments":{"expression":"10 / 0"}}'
            ),
            provider="test",
        ),
        BrainResponse(
            content=(
                '{"action":"response",'
                '"message":"I could not divide by zero."}'
            ),
            provider="test",
        ),
    ]

    brain = RecordingBrain(*responses)
    core = _brain_wired_core(tmp_path, brain)

    response = core.process("Try 10 divided by 0")

    assert response.provider == "test"
    assert response.content == "I could not divide by zero."
    assert len(brain.requests) == 2


def test_summary_quality_formats_tool_output_for_the_user(tmp_path):
    responses = [
        BrainResponse(
            content=(
                '{"action":"tool","tool":"calculator",'
                '"arguments":{"expression":"99 + 1"}}'
            ),
            provider="test",
        ),
        BrainResponse(
            content=(
                '{"action":"response",'
                '"message":"The final result is one hundred."}'
            ),
            provider="test",
        ),
    ]

    brain = RecordingBrain(*responses)
    core = _brain_wired_core(tmp_path, brain)

    response = core.process("Add 99 and 1")

    assert response.provider == "test"
    assert response.content == "The final result is one hundred."
    assert '"action"' not in response.content


def test_process_returns_within_reasonable_latency(tmp_path):
    class FastBrain(BrainProvider):
        def generate(self, request: BrainRequest) -> BrainResponse:
            del request
            return BrainResponse(content="Done", provider="test")

    core = _brain_wired_core(tmp_path, FastBrain())
    start = time.perf_counter()

    response = core.process("What is 99 + 1?")

    elapsed = time.perf_counter() - start

    assert response.content == "Done"
    assert elapsed < 0.5
