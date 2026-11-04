from pathlib import Path

from elara.tools.file_read import FileReadTool


def test_file_read_reads_utf8_file(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text(
        "print('hello')\n",
        encoding="utf-8",
    )

    tool = FileReadTool(workspace=tmp_path)

    result = tool.execute(path="example.py")

    assert result.success is True
    assert result.output == "print('hello')\n"
    assert result.error is None


def test_file_read_rejects_empty_path(tmp_path: Path):
    tool = FileReadTool(workspace=tmp_path)

    result = tool.execute(path="")

    assert result.success is False
    assert result.error == "File path cannot be empty"


def test_file_read_rejects_missing_file(tmp_path: Path):
    tool = FileReadTool(workspace=tmp_path)

    result = tool.execute(path="missing.py")

    assert result.success is False
    assert result.error == "File not found: missing.py"


def test_file_read_rejects_directory(tmp_path: Path):
    (tmp_path / "folder").mkdir()

    tool = FileReadTool(workspace=tmp_path)

    result = tool.execute(path="folder")

    assert result.success is False
    assert result.error == "Path is not a file: folder"


def test_file_read_rejects_path_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside.py"
    outside.write_text("secret", encoding="utf-8")

    tool = FileReadTool(workspace=tmp_path)

    result = tool.execute(path="../outside.py")

    assert result.success is False
    assert result.error == "File path is outside the ELARA workspace"


def test_file_read_rejects_oversized_file(tmp_path: Path):
    file_path = tmp_path / "large.txt"
    file_path.write_text("1234567890", encoding="utf-8")

    tool = FileReadTool(
        workspace=tmp_path,
        max_bytes=5,
    )

    result = tool.execute(path="large.txt")

    assert result.success is False
    assert result.error == "File exceeds maximum allowed size (5 bytes)"


def test_file_read_schema():
    tool = FileReadTool()

    assert tool.schema.name == "file_read"
    assert len(tool.schema.parameters) == 1
    assert tool.schema.parameters[0].name == "path"
    assert tool.schema.parameters[0].type == "string"
    assert tool.schema.parameters[0].required is True

def test_file_read_rejects_absolute_path_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside_absolute.py"
    outside.write_text("secret", encoding="utf-8")

    tool = FileReadTool(workspace=tmp_path)

    result = tool.execute(path=str(outside))

    assert result.success is False
    assert result.error == "File path is outside the ELARA workspace"
