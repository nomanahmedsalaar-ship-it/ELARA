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


def test_core_passes_identity_personality_and_state_to_brain(tmp_path):
    brain = RecordingBrain()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
    )

    core.process("Hello ELARA")

    assert brain.request is not None

    assert brain.request.identity_context
    assert "ELARA" in brain.request.identity_context
    assert "Noman" in brain.request.identity_context

    assert brain.request.personality_context
    assert "Tone: calm" in brain.request.personality_context

    assert brain.request.state_context
    assert "Online: False" in brain.request.state_context
    assert "Mode: offline" in brain.request.state_context
