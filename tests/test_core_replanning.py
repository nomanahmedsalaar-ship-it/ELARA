from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore


class ReplanningBrain(BrainProvider):
    def __init__(self):
        self.calls = 0

    def generate(self, request):
        self.calls += 1

        if self.calls == 1:
            return BrainResponse(
                content='{"steps":[{"id":"broken","description":"Broken calculation","tool":"calculator","arguments":{"expression":123},"depends_on":[]}]}',
                provider="test",
            )

        return BrainResponse(
            content='{"steps":[{"id":"recovered","description":"Recovered calculation","tool":"calculator","arguments":{"expression":"100"},"depends_on":[]}]}',
            provider="test",
        )


def test_core_process_replans_failed_execution(tmp_path):
    brain = ReplanningBrain()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=brain,
        max_replan_attempts=1,
    )

    response = core.process(
        "Calculate the requested value",
        task_type="execution",
        capabilities=("calculate",),
    )

    assert response.provider == "execution"
    assert response.content == "100"
    assert brain.calls == 2
