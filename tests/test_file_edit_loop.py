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
            content='{"action":"response","message":"File created."}',
            provider="test",
        )


def test_tool_loop_executes_file_edit(tmp_path: Path):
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

    # Loop returns after file_edit gets APPROVAL_REQUIRED
    assert result.tool_calls == 1
    assert result.response.content == '{"action":"response","message":"File created."}'

    # The first tool call failed with APPROVAL_REQUIRED
    assert "APPROVAL_REQUIRED" in brain.requests[1].message

    # Provide approval to execute the pending file_edit
    approval_result = runner.provide_approval("YES")
    assert approval_result.success is True
    assert "File written successfully" in approval_result.output

    file_path = tmp_path / "example.py"
    assert file_path.exists()
    assert file_path.read_text(encoding="utf-8") == "print('hello')\n"

    assert len(brain.requests) == 2
