from pathlib import Path

from elara.tools.file_move import FileMoveTool
from elara.tools.safety_policy import ToolSafetyPolicy


def test_file_move_requires_arguments(tmp_path: Path):
    policy = ToolSafetyPolicy()
    tool = FileMoveTool(workspace=tmp_path)

    allowed, error = policy.validate(tool, {})

    assert allowed is False
    assert error == "File move requires arguments"


def test_file_move_requires_confirmation(tmp_path: Path):
    policy = ToolSafetyPolicy()
    tool = FileMoveTool(workspace=tmp_path)

    allowed, error = policy.validate(
        tool,
        {
            "source": "source.txt",
            "destination": "moved.txt",
            "confirm": False,
        },
    )

    assert allowed is False
    assert error == "File move requires explicit confirmation"


def test_file_move_allowed_with_confirmation(tmp_path: Path):
    policy = ToolSafetyPolicy()
    tool = FileMoveTool(workspace=tmp_path)

    allowed, error = policy.validate(
        tool,
        {
            "source": "source.txt",
            "destination": "moved.txt",
            "confirm": True,
        },
    )

    assert allowed is True
    assert error is None
