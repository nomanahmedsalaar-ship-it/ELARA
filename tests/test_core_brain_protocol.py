from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore


class RecordingBrain(BrainProvider):
    def __init__(self):
        self.request = None

    def generate(self, request):
        self.request = request
        return BrainResponse(
            content="ok",
            provider="test",
        )


def test_core_passes_tool_protocol_to_brain(tmp_path):
    brain = RecordingBrain()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
    )

    core.process("Calculate 2 + 2")

    assert brain.request is not None
    assert brain.request.tool_protocol
    assert "valid JSON only" in brain.request.tool_protocol
    assert "calculator" in brain.request.tool_protocol
