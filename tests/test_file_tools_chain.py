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

    # Chain: file_read (ok), file_edit (blocked by approval), file_read (ok)
    # The loop sees 3 tool calls: file_read, file_edit (blocked), file_read
    assert result.tool_calls == 3
    assert len(brain.requests) == 4

    # First file_read result
    assert "ELARA chained content" in brain.requests[1].message

    # file_edit was blocked by approval gate
    assert "APPROVAL_REQUIRED" in brain.requests[2].message

    # Second file_read result  
    assert "Tool result:" in brain.requests[3].message

    # Provide approval to execute the pending file_edit
    approval_result = runner.provide_approval("YES")
    assert approval_result.success is True
    assert "File written successfully: copy.txt" in approval_result.output

    assert result.response.content == (
        '{"action":"response","message":"File copied and verified."}'
    )

    target = tmp_path / "copy.txt"
    assert target.exists()
    assert target.read_text(encoding="utf-8") == "ELARA chained content"
