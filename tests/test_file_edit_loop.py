import json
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
    registry = ToolRegistry()
    registry.register(FileEditTool(workspace=tmp_path))

    runner = ToolDecisionRunner(
        validator=ToolDecisionValidator(registry),
        executor=ToolExecutor(registry),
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

    assert result.tool_calls == 1
    assert result.response.content == '{"action":"response","message":"File created."}'

    file_path = tmp_path / "example.py"

    assert file_path.exists()
    assert file_path.read_text(encoding="utf-8") == "print('hello')\n"

    assert len(brain.requests) == 2
    assert "Tool result:" in brain.requests[1].message
    assert "File written successfully" in brain.requests[1].message


