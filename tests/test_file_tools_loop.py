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
from elara.tools.approval_manager import ApprovalManager


class FilePipelineBrain(BrainProvider):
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
                    '"content":"ELARA pipeline copied"}}'
                ),
                provider="test",
            ),
            BrainResponse(
                content=(
                    '{"action":"response",'
                    '"message":"File pipeline completed."}'
                ),
                provider="test",
            ),
        ]
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        if not self.responses:
            raise AssertionError("FilePipelineBrain has no response left")

        return self.responses.pop(0)


def test_tool_loop_supports_multiple_file_tools(tmp_path: Path):
    source = tmp_path / "source.txt"
    source.write_text("Original content", encoding="utf-8")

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
    brain = FilePipelineBrain()
    loop = ToolCallingLoop(brain=brain, decision_service=service)

    result = loop.run(
        BrainRequest(message="Read source.txt and create copy.txt")
    )

    assert result.tool_calls == 2
    assert len(brain.requests) == 2
    assert "Tool result:" in brain.requests[1].message
    assert "Original content" in brain.requests[1].message
    assert "Guardian-backed human approval is unavailable" in result.response.content
    assert "No protected action was executed." in result.response.content
    assert not (tmp_path / "copy.txt").exists()
