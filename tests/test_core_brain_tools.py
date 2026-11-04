from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore


class RecordingBrain(BrainProvider):
    def __init__(self):
        self.request = None

    def generate(self, request):
        self.request = request
        return BrainResponse(
            content='{"action":"response","message":"ok"}',
            provider="test",
        )


def test_core_passes_tool_context_to_brain(tmp_path):
    brain = RecordingBrain()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
    )

    core.process("Calculate 2 + 2")

    assert brain.request is not None
    assert "calculator" in brain.request.tool_context
    assert "basic arithmetic" in brain.request.tool_context
    assert "expression" in brain.request.tool_context
    assert "string" in brain.request.tool_context
    assert "required" in brain.request.tool_context

def test_core_passes_file_edit_tool_context_to_brain(tmp_path):
    brain = RecordingBrain()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
    )

    core.process("Create a Python file called example.py")

    assert brain.request is not None
    assert "file_edit" in brain.request.tool_context
    assert "path" in brain.request.tool_context
    assert "content" in brain.request.tool_context
    assert "string" in brain.request.tool_context
    assert "required" in brain.request.tool_context
