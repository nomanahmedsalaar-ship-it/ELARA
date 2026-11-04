from pathlib import Path

from elara.tools.file_search import FileSearchTool


def test_file_search_finds_filename(tmp_path: Path):
    (tmp_path / "calculator.py").write_text(
        "print('hello')",
        encoding="utf-8",
    )

    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(query="calculator")

    assert result.success is True
    assert result.output == "[NAME] calculator.py"


def test_file_search_finds_content(tmp_path: Path):
    file_path = tmp_path / "example.py"
    file_path.write_text(
        "ToolRegistry is used here.",
        encoding="utf-8",
    )

    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(query="ToolRegistry")

    assert result.success is True
    assert result.output == "[CONTENT] example.py"


def test_file_search_can_search_filename_only(tmp_path: Path):
    (tmp_path / "target.py").write_text(
        "secretword",
        encoding="utf-8",
    )
    (tmp_path / "other.py").write_text(
        "target",
        encoding="utf-8",
    )

    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(
        query="target",
        filename_only=True,
    )

    assert result.success is True
    assert "[NAME] target.py" in result.output
    assert "[CONTENT] other.py" not in result.output


def test_file_search_is_recursive(tmp_path: Path):
    nested = tmp_path / "src" / "nested"
    nested.mkdir(parents=True)

    (nested / "helper.py").write_text(
        "special_marker",
        encoding="utf-8",
    )

    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(query="special_marker")

    assert result.success is True
    assert result.output == "[CONTENT] src/nested/helper.py"


def test_file_search_can_limit_search_path(tmp_path: Path):
    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir()
    tests.mkdir()

    (src / "main.py").write_text(
        "unique_value",
        encoding="utf-8",
    )
    (tests / "test_main.py").write_text(
        "unique_value",
        encoding="utf-8",
    )

    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(
        query="unique_value",
        path="src",
    )

    assert result.success is True
    assert result.output == "[CONTENT] src/main.py"


def test_file_search_skips_excluded_directories(tmp_path: Path):
    for directory in [".git", ".venv", "__pycache__"]:
        folder = tmp_path / directory
        folder.mkdir()
        (folder / "hidden.py").write_text(
            "forbidden_marker",
            encoding="utf-8",
        )

    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(query="forbidden_marker")

    assert result.success is True
    assert result.output == ""


def test_file_search_rejects_empty_query(tmp_path: Path):
    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(query="")

    assert result.success is False
    assert result.error == "Search query cannot be empty"


def test_file_search_rejects_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside"
    outside.mkdir()

    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(
        query="test",
        path=str(outside),
    )

    assert result.success is False
    assert result.error == "Search path is outside the ELARA workspace"


def test_file_search_rejects_file_path(tmp_path: Path):
    (tmp_path / "example.py").write_text(
        "hello",
        encoding="utf-8",
    )

    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(
        query="hello",
        path="example.py",
    )

    assert result.success is False
    assert result.error == "Path is not a directory: example.py"


def test_file_search_respects_result_limit(tmp_path: Path):
    for index in range(5):
        (tmp_path / f"file_{index}.txt").write_text(
            "same_marker",
            encoding="utf-8",
        )

    tool = FileSearchTool(
        workspace=tmp_path,
        max_results=2,
    )

    result = tool.execute(query="same_marker")

    assert result.success is True
    assert len(result.output.splitlines()) == 2


def test_file_search_rejects_invalid_result_limit(tmp_path: Path):
    tool = FileSearchTool(workspace=tmp_path)

    result = tool.execute(
        query="test",
        max_results=0,
    )

    assert result.success is False
    assert result.error == "max_results must be at least 1"


def test_file_search_schema():
    tool = FileSearchTool()

    assert tool.schema.name == "file_search"
    assert len(tool.schema.parameters) == 4

    assert tool.schema.parameters[0].name == "query"
    assert tool.schema.parameters[0].type == "string"
    assert tool.schema.parameters[0].required is True

    assert tool.schema.parameters[1].name == "path"
    assert tool.schema.parameters[1].type == "string"

    assert tool.schema.parameters[2].name == "filename_only"
    assert tool.schema.parameters[2].type == "boolean"

    assert tool.schema.parameters[3].name == "max_results"
    assert tool.schema.parameters[3].type == "integer"
