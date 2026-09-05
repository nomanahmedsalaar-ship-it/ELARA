from elara.tools.executor import ToolExecutor
from elara.tools.file_move import FileMoveTool
from elara.tools.registry import ToolRegistry


def create_executor(tmp_path):
    registry = ToolRegistry()
    registry.register(FileMoveTool(workspace=tmp_path))
    return ToolExecutor(registry=registry)


def test_executor_moves_file(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "moved.txt"

    source.write_text("hello", encoding="utf-8")

    executor = create_executor(tmp_path)

    result = executor.execute(
        "file_move",
        {
            "source": "source.txt",
            "destination": "moved.txt",
            "confirm": True,
        },
    )

    assert result.success is True
    assert not source.exists()
    assert destination.read_text(encoding="utf-8") == "hello"


def test_executor_blocks_file_move_without_confirmation(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("hello", encoding="utf-8")

    executor = create_executor(tmp_path)

    result = executor.execute(
        "file_move",
        {
            "source": "source.txt",
            "destination": "moved.txt",
            "confirm": False,
        },
    )

    assert result.success is False
    assert result.error == "File move requires explicit confirmation"
    assert source.exists()


def test_executor_rejects_invalid_file_move_arguments(tmp_path):
    executor = create_executor(tmp_path)

    result = executor.execute(
        "file_move",
        {
            "source": "source.txt",
            "confirm": True,
        },
    )

    assert result.success is False
    assert "destination" in result.error


def test_executor_blocks_file_move_outside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    registry = ToolRegistry()
    registry.register(FileMoveTool(workspace=workspace))

    executor = ToolExecutor(registry=registry)

    result = executor.execute(
        "file_move",
        {
            "source": "../outside.txt",
            "destination": "moved.txt",
            "confirm": True,
        },
    )

    assert result.success is False
    assert result.error == "Path is outside the workspace"
    assert outside.exists()


def test_executor_blocks_protected_file_move(tmp_path):
    protected = tmp_path / ".git"
    protected.mkdir()

    source = protected / "config.txt"
    source.write_text("protected", encoding="utf-8")

    executor = create_executor(tmp_path)

    result = executor.execute(
        "file_move",
        {
            "source": ".git/config.txt",
            "destination": "config.txt",
            "confirm": True,
        },
    )

    assert result.success is False
    assert result.error == "Protected source path cannot be moved"
    assert source.exists()
