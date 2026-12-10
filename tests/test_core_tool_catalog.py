from elara.core import ElaraCore
from elara.tools import ToolRegistry


def test_core_exposes_default_tool_catalog(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    tools = core.list_tools()

    assert len(tools) == 51
    assert {tool["name"] for tool in tools} == {
        "calculator",
        "terminal",
        "execute_code",
        "weather",
        "vision_analyze",
        "text_to_speech",
        "speech_to_text",
        "tool_search",
        "tool_describe",
        "tool_call",
        "file_read",
        "file_edit",
        "file_list",
        "file_search",
        "file_info",
        "file_delete",
        "file_move",
        "file_write",
        "patch",
        "web_search",
        "web_extract",
        "browser_navigate",
        "browser_click",
        "browser_type",
        "browser_screenshot",
        "browser_extract",
        "browser_scroll",
        "browser_back",
        "browser_forward",
        "browser_press",
        "browser_get_images",
        "browser_vision",
        "browser_console",
        "browser_cdp",
        "browser_dialog",
        "browser_exec",
        "browser_vault",
        "browser_session",
        "skills_list",
        "skill_view",
        "skill_manage",
        "session_search",
        "session_manage",
        "process_manage",
        "todo_list",
        "cronjob_manage",
        "computer_use",
        "manage_connections",
        "delegate_task",
        "clarify",
        "memory",
    }


def test_core_catalog_contains_calculator_schema(tmp_path):
    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
    )

    tools = core.list_tools()

    calculator = next(tool for tool in tools if tool["name"] == "calculator")

    assert calculator["description"] == (
        "Performs basic arithmetic calculations."
    )
    assert calculator["parameters"][0]["name"] == "expression"
    assert calculator["parameters"][0]["type"] == "string"
    assert calculator["parameters"][0]["required"] is True


def test_core_custom_registry_is_reflected_in_catalog(tmp_path):
    registry = ToolRegistry()

    core = ElaraCore(
        memory_path=tmp_path / "memory.json",
        tool_registry=registry,
    )

    assert core.list_tools() == []