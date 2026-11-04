from pathlib import Path

from elara.tools.file_move import FileMoveTool


def test_moves_file_successfully(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "moved.txt"

    source.write_text("hello", encoding="utf-8")

    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="source.txt",
        destination="moved.txt",
        confirm=True,
    )

    assert result.success is True
    assert "source.txt -> moved.txt" in result.output
    assert not source.exists()
    assert destination.read_text(encoding="utf-8") == "hello"


def test_creates_destination_parent_directories(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("hello", encoding="utf-8")

    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="source.txt",
        destination="archive/2026/moved.txt",
        confirm=True,
    )

    assert result.success is True
    assert not source.exists()
    assert (
        tmp_path / "archive" / "2026" / "moved.txt"
    ).read_text(encoding="utf-8") == "hello"


def test_requires_source(tmp_path):
    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="",
        destination="moved.txt",
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Source path cannot be empty"


def test_requires_destination(tmp_path):
    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="source.txt",
        destination="",
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Destination path cannot be empty"


def test_requires_confirmation(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("hello", encoding="utf-8")

    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="source.txt",
        destination="moved.txt",
        confirm=False,
    )

    assert result.success is False
    assert result.error == "File move requires explicit confirmation"
    assert source.exists()


def test_rejects_missing_source(tmp_path):
    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="missing.txt",
        destination="moved.txt",
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Source file not found: missing.txt"


def test_rejects_existing_destination(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "destination.txt"

    source.write_text("source", encoding="utf-8")
    destination.write_text("existing", encoding="utf-8")

    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="source.txt",
        destination="destination.txt",
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Destination already exists: destination.txt"
    assert source.exists()
    assert destination.read_text(encoding="utf-8") == "existing"


def test_rejects_directory_source(tmp_path):
    source_dir = tmp_path / "folder"
    source_dir.mkdir()

    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="folder",
        destination="moved",
        confirm=True,
    )

    assert result.success is False
    assert result.error == (
        "Directories cannot be moved by FileMoveTool"
    )


def test_rejects_path_outside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    tool = FileMoveTool(workspace=workspace)

    result = tool.execute(
        source="../outside.txt",
        destination="moved.txt",
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Path is outside the workspace"
    assert outside.exists()


def test_rejects_protected_source(tmp_path):
    protected = tmp_path / ".venv"
    protected.mkdir()
    source = protected / "test.txt"
    source.write_text("protected", encoding="utf-8")

    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source=".venv/test.txt",
        destination="moved.txt",
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Protected source path cannot be moved"
    assert source.exists()


def test_rejects_protected_destination(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("hello", encoding="utf-8")

    protected = tmp_path / ".git"
    protected.mkdir()

    tool = FileMoveTool(workspace=tmp_path)

    result = tool.execute(
        source="source.txt",
        destination=".git/moved.txt",
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Protected destination path cannot be used"
    assert source.exists()


def test_rejects_long_source_path(tmp_path):
    tool = FileMoveTool(workspace=tmp_path)

    source = "a" * (tool.MAX_PATH_LENGTH + 1)

    result = tool.execute(
        source=source,
        destination="moved.txt",
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Source path is too long"


def test_rejects_long_destination_path(tmp_path):
    tool = FileMoveTool(workspace=tmp_path)

    destination = "a" * (tool.MAX_PATH_LENGTH + 1)

    result = tool.execute(
        source="source.txt",
        destination=destination,
        confirm=True,
    )

    assert result.success is False
    assert result.error == "Destination path is too long"


def test_schema_contains_expected_parameters(tmp_path):
    tool = FileMoveTool(workspace=tmp_path)

    schema = tool.schema

    assert schema.name == "file_move"
    assert {
        parameter.name
        for parameter in schema.parameters
    } == {
        "source",
        "destination",
        "confirm",
    }
