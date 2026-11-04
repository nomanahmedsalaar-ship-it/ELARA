from pathlib import Path

from elara.tools.file_list import FileListTool


def test_file_list_lists_files_and_directories(tmp_path: Path):
    (tmp_path / "folder").mkdir()
    (tmp_path / "example.py").write_text(
        "print('hello')",
        encoding="utf-8",
    )

    tool = FileListTool(workspace=tmp_path)

    result = tool.execute()

    assert result.success is True
    assert "[DIR]  folder/" in result.output
    assert "[FILE] example.py" in result.output


def test_file_list_lists_requested_directory(tmp_path: Path):
    folder = tmp_path / "src"
    folder.mkdir()
    (folder / "main.py").write_text(
        "print('hello')",
        encoding="utf-8",
    )

    tool = FileListTool(workspace=tmp_path)

    result = tool.execute(path="src")

    assert result.success is True
    assert result.output == "[FILE] main.py"


def test_file_list_recursive(tmp_path: Path):
    folder = tmp_path / "src"
    nested = folder / "nested"
    nested.mkdir(parents=True)

    (folder / "main.py").write_text("main", encoding="utf-8")
    (nested / "helper.py").write_text("helper", encoding="utf-8")

    tool = FileListTool(workspace=tmp_path)

    result = tool.execute(recursive=True)

    assert result.success is True
    assert "[DIR]  src/" in result.output
    assert "[DIR]  src/nested/" in result.output
    assert "[FILE] src/main.py" in result.output
    assert "[FILE] src/nested/helper.py" in result.output


def test_file_list_rejects_missing_directory(tmp_path: Path):
    tool = FileListTool(workspace=tmp_path)

    result = tool.execute(path="missing")

    assert result.success is False
    assert result.error == "Directory not found: missing"


def test_file_list_rejects_file(tmp_path: Path):
    (tmp_path / "example.py").write_text("hello", encoding="utf-8")

    tool = FileListTool(workspace=tmp_path)

    result = tool.execute(path="example.py")

    assert result.success is False
    assert result.error == "Path is not a directory: example.py"


def test_file_list_rejects_path_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside"

    tool = FileListTool(workspace=tmp_path)

    result = tool.execute(path=str(outside))

    assert result.success is False
    assert result.error == "Directory path is outside the ELARA workspace"


def test_file_list_hides_pycache(tmp_path: Path):
    pycache = tmp_path / "__pycache__"
    pycache.mkdir()
    (pycache / "module.pyc").write_bytes(b"data")

    tool = FileListTool(workspace=tmp_path)

    result = tool.execute(recursive=True)

    assert result.success is True
    assert "__pycache__" not in result.output


def test_file_list_schema():
    tool = FileListTool()

    assert tool.schema.name == "file_list"
    assert len(tool.schema.parameters) == 2
    assert tool.schema.parameters[0].name == "path"
    assert tool.schema.parameters[0].type == "string"
    assert tool.schema.parameters[0].required is False
    assert tool.schema.parameters[1].name == "recursive"
    assert tool.schema.parameters[1].type == "boolean"
    assert tool.schema.parameters[1].required is False
