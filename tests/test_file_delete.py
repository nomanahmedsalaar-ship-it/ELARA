from pathlib import Path

from elara.tools.file_delete import FileDeleteTool


def test_delete_file_success(tmp_path: Path):
    target = tmp_path / "test.txt"
    target.write_text("hello", encoding="utf-8")

    tool = FileDeleteTool(tmp_path)

    result = tool.execute(
        path="test.txt",
        confirm=True,
    )

    assert result.success is True
    assert not target.exists()


def test_delete_requires_confirmation(tmp_path: Path):
    target = tmp_path / "test.txt"
    target.write_text("hello", encoding="utf-8")

    tool = FileDeleteTool(tmp_path)

    result = tool.execute(path="test.txt")

    assert result.success is False
    assert "confirmation" in result.error.lower()
    assert target.exists()


def test_delete_missing_file(tmp_path: Path):
    tool = FileDeleteTool(tmp_path)

    result = tool.execute(
        path="missing.txt",
        confirm=True,
    )

    assert result.success is False
    assert "not found" in result.error.lower()


def test_delete_directory_rejected(tmp_path: Path):
    target = tmp_path / "folder"
    target.mkdir()

    tool = FileDeleteTool(tmp_path)

    result = tool.execute(
        path="folder",
        confirm=True,
    )

    assert result.success is False
    assert "directories" in result.error.lower()
    assert target.exists()


def test_delete_outside_workspace_rejected(tmp_path: Path):
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside.txt"

    workspace.mkdir()
    outside.write_text("protected", encoding="utf-8")

    tool = FileDeleteTool(workspace)

    result = tool.execute(
        path="../outside.txt",
        confirm=True,
    )

    assert result.success is False
    assert "outside" in result.error.lower()
    assert outside.exists()


def test_delete_protected_git_path_rejected(tmp_path: Path):
    git_dir = tmp_path / ".git"
    git_dir.mkdir()

    target = git_dir / "config"
    target.write_text("protected", encoding="utf-8")

    tool = FileDeleteTool(tmp_path)

    result = tool.execute(
        path=".git/config",
        confirm=True,
    )

    assert result.success is False
    assert "protected" in result.error.lower()
    assert target.exists()


def test_delete_protected_venv_path_rejected(tmp_path: Path):
    venv_dir = tmp_path / ".venv"
    venv_dir.mkdir()

    target = venv_dir / "test.txt"
    target.write_text("protected", encoding="utf-8")

    tool = FileDeleteTool(tmp_path)

    result = tool.execute(
        path=".venv/test.txt",
        confirm=True,
    )

    assert result.success is False
    assert "protected" in result.error.lower()
    assert target.exists()


def test_delete_empty_path_rejected(tmp_path: Path):
    tool = FileDeleteTool(tmp_path)

    result = tool.execute(
        path="",
        confirm=True,
    )

    assert result.success is False
    assert "empty" in result.error.lower()
