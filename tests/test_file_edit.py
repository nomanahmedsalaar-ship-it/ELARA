from pathlib import Path

from elara.tools.file_edit import FileEditTool


def test_file_edit_creates_file(tmp_path: Path):
    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="example.py",
        content="print('hello')\n",
        confirm=True,
    )

    assert result.success is True
    assert (tmp_path / "example.py").read_text(encoding="utf-8") == (
        "print('hello')\n"
    )


def test_file_edit_overwrites_existing_file(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text("old\n", encoding="utf-8")

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="example.py",
        content="new\n",
    )

    assert result.success is True
    assert file_path.read_text(encoding="utf-8") == "new\n"


def test_file_edit_rejects_empty_path(tmp_path: Path):
    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(path="", content="hello")

    assert result.success is False
    assert result.error == "File path cannot be empty"


def test_file_edit_rejects_path_outside_workspace(tmp_path: Path):
    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="../outside.py",
        content="secret",
    )

    assert result.success is False
    assert result.error == "File path is outside the ELARA workspace"


def test_file_edit_rejects_absolute_path_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside_absolute.py"

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path=str(outside),
        content="secret",
    )

    assert result.success is False
    assert result.error == "File path is outside the ELARA workspace"


def test_file_edit_rejects_directory(tmp_path: Path):
    (tmp_path / "folder").mkdir()

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="folder",
        content="hello",
    )

    assert result.success is False
    assert result.error == "Path is not a file: folder"


def test_file_edit_rejects_oversized_content(tmp_path: Path):
    tool = FileEditTool(
        workspace=tmp_path,
        max_bytes=5,
    )

    result = tool.execute(
        path="large.txt",
        content="1234567890",
    )

    assert result.success is False
    assert result.error == (
        "Content exceeds maximum allowed size (5 bytes)"
    )


def test_file_edit_schema():
    tool = FileEditTool()

    assert tool.schema.name == "file_edit"
    assert len(tool.schema.parameters) == 5

    parameters = {
        parameter.name: parameter
        for parameter in tool.schema.parameters
    }

    assert parameters["path"].type == "string"
    assert parameters["path"].required is True

    assert parameters["content"].type == "string"
    assert parameters["content"].required is False

    assert parameters["find"].type == "string"
    assert parameters["find"].required is False

    assert parameters["replace"].type == "string"
    assert parameters["replace"].required is False

    assert parameters["expected_replacements"].type == "integer"
    assert parameters["expected_replacements"].required is False


def test_file_edit_performs_controlled_replacement(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text(
        "value = 1\n",
        encoding="utf-8",
    )

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="example.py",
        find="value = 1",
        replace="value = 2",
        expected_replacements=1,
    )

    assert result.success is True
    assert "1 replacement" in result.output
    assert file_path.read_text(encoding="utf-8") == "value = 2\n"


def test_file_edit_rejects_missing_find_text(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text(
        "value = 1\n",
        encoding="utf-8",
    )

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="example.py",
        find="value = 99",
        replace="value = 2",
    )

    assert result.success is False
    assert result.error == "Find text was not found in file"


def test_file_edit_rejects_replacement_count_mismatch(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text(
        "value = 1\nvalue = 1\n",
        encoding="utf-8",
    )

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="example.py",
        find="value = 1",
        replace="value = 2",
        expected_replacements=1,
    )

    assert result.success is False
    assert result.error == (
        "Replacement count mismatch: expected 1, found 2"
    )

    assert file_path.read_text(encoding="utf-8") == (
        "value = 1\nvalue = 1\n"
    )


def test_file_edit_rejects_too_many_replacements(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text(
        "x\nx\nx\n",
        encoding="utf-8",
    )

    tool = FileEditTool(
        workspace=tmp_path,
        max_replacements=2,
    )

    result = tool.execute(
        path="example.py",
        find="x",
        replace="y",
    )

    assert result.success is False
    assert result.error == (
        "Replacement count exceeds maximum allowed (2)"
    )

    assert file_path.read_text(encoding="utf-8") == (
        "x\nx\nx\n"
    )


def test_file_edit_rejects_partial_replacement_arguments(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text(
        "value = 1\n",
        encoding="utf-8",
    )

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="example.py",
        find="value = 1",
    )

    assert result.success is False
    assert result.error == (
        "Both find and replace are required for replacement edits"
    )


def test_file_edit_rejects_empty_find_text(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text(
        "value = 1\n",
        encoding="utf-8",
    )

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="example.py",
        find="",
        replace="value = 2",
    )

    assert result.success is False
    assert result.error == "Find text cannot be empty"


def test_file_edit_rejects_missing_file_for_replacement(tmp_path: Path):
    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="missing.py",
        find="old",
        replace="new",
    )

    assert result.success is False
    assert result.error == "File not found: missing.py"
 
 
def test_file_edit_rejects_symlink_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside_target.py"
    outside.write_text(
        "secret\n",
        encoding="utf-8",
    )

    link = tmp_path / "linked.py"

    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        import pytest
        pytest.skip("Symlink creation is not available")

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="linked.py",
        content="modified\n",
    )

    assert result.success is False
    assert result.error == "File path is outside the ELARA workspace"
    assert outside.read_text(encoding="utf-8") == "secret\n"


def test_file_edit_rejects_symlink_outside_workspace_for_replacement(
    tmp_path: Path,
):
    outside = tmp_path.parent / "outside_replace.py"
    outside.write_text(
        "secret value\n",
        encoding="utf-8",
    )

    link = tmp_path / "linked_replace.py"

    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        import pytest
        pytest.skip("Symlink creation is not available")

    tool = FileEditTool(workspace=tmp_path)

    result = tool.execute(
        path="linked_replace.py",
        find="secret",
        replace="modified",
        expected_replacements=1,
    )

    assert result.success is False
    assert result.error == "File path is outside the ELARA workspace"
    assert outside.read_text(encoding="utf-8") == "secret value\n"

