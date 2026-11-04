from elara.brain import BrainProvider, BrainResponse
from elara.core import ElaraCore


class MultiStepExecutionBrain(BrainProvider):
    def generate(self, request):
        return BrainResponse(
            content=(
                '{"steps":['
                '{"id":"first","description":"Calculate first value",'
                '"tool":"calculator","arguments":{"expression":"6 * 7"},'
                '"depends_on":[]},'
                '{"id":"second","description":"Use first result",'
                '"tool":"calculator","arguments":{"expression":{"$result":"first"}},'
                '"depends_on":["first"]}'
                ']}'
            ),
            provider="test",
        )


def test_core_process_executes_multi_step_dependency_chain(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        brain=MultiStepExecutionBrain(),
    )

    response = core.process(
        "Calculate 6 * 7 and then use that result again",
        task_type="execution",
        capabilities=("calculate",),
    )

    assert response.provider == "execution"
    assert response.content == "42\n42"
