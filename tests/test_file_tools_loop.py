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
    source.write_text(
        "Original content",
        encoding="utf-8",
    )

    registry = ToolRegistry()
    registry.register(FileReadTool(workspace=tmp_path))
    registry.register(FileEditTool(workspace=tmp_path))

    approval_manager = ApprovalManager()
    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
        approval_manager=approval_manager,
    )

    service = ToolDecisionService(
        adapter=OllamaDecisionAdapter(),
        runner=runner,
    )

    brain = FilePipelineBrain()

    loop = ToolCallingLoop(
        brain=brain,
        decision_service=service,
    )

    result = loop.run(
        BrainRequest(
            message="Read source.txt and create copy.txt"
        )
    )

    # The brain returns file_read (tool_calls=1), then file_edit (blocked by approval)
    # Loop sees file_edit fail with APPROVAL_REQUIRED, records it, then gets response
    assert result.tool_calls == 2
    assert len(brain.requests) == 3

    # file_read result is in brain.requests[1]
    assert "Tool result:" in brain.requests[1].message
    assert "Original content" in brain.requests[1].message

    # file_edit was blocked by approval gate
    assert "APPROVAL_REQUIRED" in brain.requests[2].message

    # Provide approval to execute the pending file_edit
    approval_result = runner.provide_approval("YES")
    assert approval_result.success is True
    assert "File written successfully: copy.txt" in approval_result.output

    assert result.response.content == (
        '{"action":"response","message":"File pipeline completed."}'
    )

    target = tmp_path / "copy.txt"
    assert target.exists()
    assert target.read_text(encoding="utf-8") == "ELARA pipeline copied"
