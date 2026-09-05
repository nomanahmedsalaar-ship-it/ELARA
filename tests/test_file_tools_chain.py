from pathlib import Path

from elara.brain import (
    BrainProvider,
    BrainRequest,
    BrainResponse,
    ToolCallingLoop,
)
from elara.tools import (
    FileEditTool,
    FileReadTool,
    OllamaDecisionAdapter,
    ToolDecisionRunner,
    ToolDecisionService,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
)


class ChainedFileBrain(BrainProvider):
    def __init__(self):
        self.responses = [
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"file_read",'
                    '"arguments":{"path":"source.txt"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"file_edit",'
                    '"arguments":{'
                    '"path":"copy.txt",'
                    '"content":{"$result":"file_read"}}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content=(
                    '{"action":"tool",'
                    '"tool":"file_read",'
                    '"arguments":{"path":"copy.txt"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content=(
                    '{"action":"response",'
                    '"message":"File copied and verified."}'
                ),
                provider="test",
            ),
        ]
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        if not self.responses:
            raise AssertionError("ChainedFileBrain has no response left")

        return self.responses.pop(0)


def test_tool_loop_chains_file_read_edit_and_verify(tmp_path: Path):
    source = tmp_path / "source.txt"
    source.write_text(
        "ELARA chained content",
        encoding="utf-8",
    )

    registry = ToolRegistry()
    registry.register(FileReadTool(workspace=tmp_path))
    registry.register(FileEditTool(workspace=tmp_path))

    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
    )

    service = ToolDecisionService(
        adapter=OllamaDecisionAdapter(),
        runner=runner,
    )

    brain = ChainedFileBrain()

    loop = ToolCallingLoop(
        brain=brain,
        decision_service=service,
    )

    result = loop.run(
        BrainRequest(
            message="Copy source.txt to copy.txt and verify it"
        )
    )

    assert result.tool_calls == 3
    assert len(brain.requests) == 4

    assert "ELARA chained content" in brain.requests[1].message
    assert "File written successfully: copy.txt" in brain.requests[2].message
    assert "ELARA chained content" in brain.requests[3].message

    assert result.response.content == (
        '{"action":"response","message":"File copied and verified."}'
    )

    target = tmp_path / "copy.txt"
    assert target.exists()
    assert target.read_text(encoding="utf-8") == "ELARA chained content"
