from pathlib import Path

from elara.tools.file_info import FileInfoTool


def test_file_info_returns_file_metadata(tmp_path: Path):
    target = tmp_path / "example.txt"
    target.write_text("hello", encoding="utf-8")

    tool = FileInfoTool(tmp_path)

    result = tool.execute("example.txt")

    assert result.success is True
    assert "path: example.txt" in result.output
    assert "type: file" in result.output
    assert "size: 5" in result.output
    assert "extension: .txt" in result.output
    assert "created:" in result.output
    assert "modified:" in result.output


def test_file_info_returns_directory_metadata(tmp_path: Path):
    directory = tmp_path / "src"
    directory.mkdir()

    tool = FileInfoTool(tmp_path)

    result = tool.execute("src")

    assert result.success is True
    assert "path: src" in result.output
    assert "type: directory" in result.output


def test_file_info_rejects_empty_path(tmp_path: Path):
    tool = FileInfoTool(tmp_path)

    result = tool.execute("")

    assert result.success is False
    assert "Path cannot be empty" in result.error


def test_file_info_rejects_missing_path(tmp_path: Path):
    tool = FileInfoTool(tmp_path)

    result = tool.execute("missing.txt")

    assert result.success is False
    assert "Path not found" in result.error


def test_file_info_rejects_outside_workspace(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    tool = FileInfoTool(workspace)

    result = tool.execute("../outside.txt")

    assert result.success is False
    assert "outside the ELARA workspace" in result.error


def test_file_info_schema(tmp_path: Path):
    tool = FileInfoTool(tmp_path)

    schema = tool.schema

    assert schema.name == "file_info"
    assert len(schema.parameters) == 1
    assert schema.parameters[0].name == "path"
    assert schema.parameters[0].type == "string"
    assert schema.parameters[0].required is True
