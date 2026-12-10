from elara.tools.approval import ToolApproval
from elara.tools.executor import ToolExecutor
from elara.tools.file_move import FileMoveTool
from elara.tools.registry import ToolRegistry


def _executor(tmp_path):
    registry = ToolRegistry()
    registry.register(FileMoveTool(workspace=tmp_path))
    return ToolExecutor(registry)


def test_executor_blocks_file_move_without_guardian_approval(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("do not move", encoding="utf-8")

    result = _executor(tmp_path).execute(
        "file_move",
        {"source": "source.txt", "destination": "moved.txt", "confirm": True},
    )

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error
    assert source.read_text(encoding="utf-8") == "do not move"
    assert not (tmp_path / "moved.txt").exists()


def test_executor_rejects_legacy_hardcoded_approval_for_file_move(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("do not move", encoding="utf-8")

    result = _executor(tmp_path).execute(
        "file_move",
        {"source": "source.txt", "destination": "moved.txt", "confirm": True},
        approval=ToolApproval(tool_name="file_move", approved=True),
    )

    assert result.success is False
    assert "CONTROLLED_ACTION_BLOCKED" in result.error
    assert source.read_text(encoding="utf-8") == "do not move"
    assert not (tmp_path / "moved.txt").exists()
