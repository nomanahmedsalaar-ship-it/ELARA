from pathlib import Path

from elara.tools import FileEditTool, FileMoveTool
from elara.tools.approval import ToolApproval
from elara.tools.approval_manager import ApprovalManager
from elara.tools.approval_manager import build_tool_approval as bta
from elara.tools.safety_policy import ToolSafetyPolicy


def _make_approval(tmp_path, action, target, tool_name):
    manager = ApprovalManager()
    request = manager.create_request(
        action=action,
        target=target,
        description=f"{action} on {target}",
    )
    decision = manager.check_approval(request.request_id, "YES")
    return ToolApproval(
        tool_name=tool_name,
        approved=True,
        approval_decision=decision,
    )


def test_policy_allows_read_only_tools(tmp_path):
    policy = ToolSafetyPolicy()

    from elara.tools import CalculatorTool, FileReadTool, FileListTool, FileSearchTool, FileInfoTool

    tools = (
        CalculatorTool(),
        FileReadTool(tmp_path),
        FileListTool(tmp_path),
        FileSearchTool(tmp_path),
        FileInfoTool(tmp_path),
    )

    for tool in tools:
        allowed, error = policy.validate(tool, {})

        assert allowed is True
        assert error is None


def test_policy_allows_controlled_file_edit(tmp_path):
    policy = ToolSafetyPolicy()
    tool = FileEditTool(tmp_path)

    approval = _make_approval(tmp_path, "file_edit", "test.txt", "file_edit")

    allowed, error = policy.validate(
        tool,
        {
            "path": "test.txt",
            "content": "hello",
        },
        approval=approval,
    )

    assert allowed is True
    assert error is None


def test_policy_rejects_empty_file_edit_arguments(tmp_path):
    policy = ToolSafetyPolicy()
    tool = FileEditTool(tmp_path)

    allowed, error = policy.validate(tool, {})

    assert allowed is False
    assert error == "File edit requires arguments"


def test_policy_allows_valid_terminal_command(tmp_path):
    policy = ToolSafetyPolicy()
    manager = ApprovalManager()
    from elara.tools import TerminalTool
    tool = TerminalTool()

    request = manager.create_request(
        action="terminal",
        target="Get-Location",
        description="Approval for terminal Get-Location command",
    )
    decision = manager.check_approval(request.request_id, "YES")
    approval = ToolApproval(
        tool_name="terminal",
        approved=True,
        approval_decision=decision,
    )

    allowed, error = policy.validate(
        tool,
        {"command": "Get-Location"},
        approval=approval,
    )

    assert allowed is True
    assert error is None


def test_policy_rejects_empty_terminal_command():
    policy = ToolSafetyPolicy()
    from elara.tools import TerminalTool
    tool = TerminalTool()

    allowed, error = policy.validate(
        tool,
        {"command": ""},
    )

    assert allowed is False
    assert error == "Terminal command is required"


def test_policy_rejects_unknown_tool():
    policy = ToolSafetyPolicy()

    class UnknownTool:
        name = "unknown"

    allowed, error = policy.validate(
        UnknownTool(),
        {},
    )

    assert allowed is False
    assert error == "Tool not approved by safety policy: unknown"



def test_policy_allows_safe_read_only_discovery_and_media_tools():
    policy = ToolSafetyPolicy()
    safe_tool_names = (
        "weather",
        "vision",
        "stt",
        "skills_list",
        "skill_view",
        "tool_search",
        "tool_describe",
    )

    for name in safe_tool_names:
        tool = type("ReadOnlyTool", (), {"name": name})()
        allowed, error = policy.validate(tool, {})
        assert allowed is True, name
        assert error is None, name
