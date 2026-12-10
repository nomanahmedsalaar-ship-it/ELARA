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
    source.write_text("ELARA chained content", encoding="utf-8")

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
    loop = ToolCallingLoop(brain=brain, decision_service=service)

    result = loop.run(
        BrainRequest(message="Copy source.txt to copy.txt and verify it")
    )

    # The read succeeds, but the protected edit stops the loop immediately.
    # The model never gets a chance to claim that the blocked copy succeeded.
    assert result.tool_calls == 2
    assert len(brain.requests) == 2
    assert "ELARA chained content" in brain.requests[1].message
    assert "CONTROLLED_ACTION_BLOCKED" not in brain.requests[1].message
    assert "Guardian-backed human approval is unavailable" in result.response.content
    assert "No protected action was executed." in result.response.content
    assert not (tmp_path / "copy.txt").exists()
