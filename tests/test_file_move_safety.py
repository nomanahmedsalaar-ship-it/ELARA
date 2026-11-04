from pathlib import Path

from elara.tools.file_move import FileMoveTool
from elara.tools.approval import ToolApproval
from elara.tools.approval_manager import ApprovalManager
from elara.tools.approval_manager import build_tool_approval as bta
from elara.tools.safety_policy import ToolSafetyPolicy


def _make_move_approval(tmp_path, source="source.txt", target="source.txt"):
    manager = ApprovalManager()
    request = manager.create_request(
        action="file_move",
        target=source,
        description=f"Move {source}",
    )
    decision = manager.check_approval(request.request_id, "YES")
    return ToolApproval(
        tool_name="file_move",
        approved=True,
        approval_decision=decision,
    )


def test_file_move_requires_arguments(tmp_path: Path):
    policy = ToolSafetyPolicy()
    tool = FileMoveTool(workspace=tmp_path)

    allowed, error = policy.validate(tool, {})

    assert allowed is False
    assert error == "File move requires arguments"


def test_file_move_requires_confirmation(tmp_path: Path):
    policy = ToolSafetyPolicy()
    tool = FileMoveTool(workspace=tmp_path)

    approval = _make_move_approval(tmp_path)

    allowed, error = policy.validate(
        tool,
        {
            "source": "source.txt",
            "destination": "moved.txt",
            "confirm": False,
        },
        approval=approval,
    )

    assert allowed is False
    assert error == "File move requires explicit confirmation"


def test_file_move_allowed_with_confirmation(tmp_path: Path):
    policy = ToolSafetyPolicy()
    tool = FileMoveTool(workspace=tmp_path)

    approval = _make_move_approval(tmp_path)

    allowed, error = policy.validate(
        tool,
        {
            "source": "source.txt",
            "destination": "moved.txt",
            "confirm": True,
        },
        approval=approval,
    )

    assert allowed is True
    assert error is None
