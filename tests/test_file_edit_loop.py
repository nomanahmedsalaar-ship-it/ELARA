from pathlib import Path
from elara.brain import (
    BrainProvider,
    BrainRequest,
    BrainResponse,
    ToolCallingLoop,
)
from elara.tools import (
    FileEditTool,
    OllamaDecisionAdapter,
    ToolDecisionRunner,
    ToolDecisionService,
    ToolDecisionValidator,
    ToolExecutor,
    ToolRegistry,
)
from elara.tools.approval_manager import ApprovalManager
import json


class FileEditBrain(BrainProvider):
    def __init__(self):
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        if len(self.requests) == 1:
            return BrainResponse(
                content=json.dumps(
                    {
                        "action": "tool",
                        "tool": "file_edit",
                        "arguments": {
                            "path": "example.py",
                            "content": "print('hello')\n",
                        },
                    }
                ),
                provider="test",
            )

        return BrainResponse(
            content='{"action":"response","message":"File edit was blocked pending Guardian approval."}',
            provider="test",
        )


def test_tool_loop_surfaces_guardian_block_for_file_edit(tmp_path: Path):
    import json
    
    registry = ToolRegistry()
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

    brain = FileEditBrain()

    loop = ToolCallingLoop(
        brain=brain,
        decision_service=service,
    )

    result = loop.run(
        BrainRequest(
            message="Create example.py containing hello"
        )
    )

    # The loop surfaces the controlled-action block to the model.
    assert result.tool_calls == 1
    assert "Guardian-backed human approval is unavailable" in result.response.content
    assert "No protected action was executed." in result.response.content
    assert len(brain.requests) == 1

    # No file is written without Guardian-backed human approval.
    file_path = tmp_path / "example.py"
    assert not file_path.exists()

    assert len(brain.requests) == 2
