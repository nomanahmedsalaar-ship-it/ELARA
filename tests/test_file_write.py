from pathlib import Path

from elara.tools.file_write import FileWriteTool


def test_file_write_creates_file_with_content(tmp_path: Path):
    tool = FileWriteTool(workspace=tmp_path)

    result = tool.execute(path="new_file.txt", content="hello world\n")

    assert result.success is True
    assert result.output == "File written successfully: new_file.txt"
    assert result.error is None

    written = (tmp_path / "new_file.txt").read_text(encoding="utf-8")
    assert written == "hello world\n"


def test_file_write_overwrites_existing_file(tmp_path: Path):
    file_path = tmp_path / "existing.txt"
    file_path.write_text("old content", encoding="utf-8")

    tool = FileWriteTool(workspace=tmp_path)

    result = tool.execute(path="existing.txt", content="new content")

    assert result.success is True
    assert result.output == "File written successfully: existing.txt"

    written = file_path.read_text(encoding="utf-8")
    assert written == "new content"


def test_file_write_creates_parent_directories(tmp_path: Path):
    tool = FileWriteTool(workspace=tmp_path)

    result = tool.execute(
        path="deep/nested/path/file.txt", content="nested"
    )

    assert result.success is True
    assert result.output == "File written successfully: deep/nested/path/file.txt"

    written = (
        tmp_path / "deep" / "nested" / "path" / "file.txt"
    ).read_text(encoding="utf-8")
    assert written == "nested"


def test_file_write_rejects_empty_path(tmp_path: Path):
    tool = FileWriteTool(workspace=tmp_path)

    result = tool.execute(path="", content="hello")

    assert result.success is False
    assert result.error == "File path cannot be empty"


def test_file_write_rejects_path_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    tool = FileWriteTool(workspace=tmp_path)

    result = tool.execute(path="../outside.txt", content="hacked")

    assert result.success is False
    assert result.error == "File path is outside the ELARA workspace"


def test_file_write_rejects_oversized_content(tmp_path: Path):
    tool = FileWriteTool(workspace=tmp_path, max_bytes=5)

    result = tool.execute(path="big.txt", content="too large")

    assert result.success is False
    assert result.error == (
        "Content exceeds maximum allowed size (5 bytes)"
    )


def test_file_write_rejects_directory_target(tmp_path: Path):
    (tmp_path / "afolder").mkdir()

    tool = FileWriteTool(workspace=tmp_path)

    result = tool.execute(path="afolder", content="text")

    assert result.success is False
    assert result.error == "Path is not a file: afolder"


def test_file_write_schema():
    tool = FileWriteTool()

    assert tool.schema.name == "file_write"
    assert len(tool.schema.parameters) == 2
    assert tool.schema.parameters[0].name == "path"
    assert tool.schema.parameters[0].type == "string"
    assert tool.schema.parameters[0].required is True
    assert tool.schema.parameters[1].name == "content"
    assert tool.schema.parameters[1].type == "string"
    assert tool.schema.parameters[1].required is True
