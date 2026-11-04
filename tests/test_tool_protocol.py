from elara.tools import ToolProtocol


def test_protocol_contains_response_contract():
    protocol = ToolProtocol().instructions()

    assert '{"action":"response","message":"YOUR_FINAL_ANSWER"}' in protocol


def test_protocol_contains_tool_contract():
    protocol = ToolProtocol().instructions()

    assert '"action":"tool"' in protocol
    assert '"tool":"TOOL_NAME"' in protocol
    assert '"arguments":{}' in protocol


def test_protocol_requires_valid_json():
    protocol = ToolProtocol().instructions()

    assert "Return valid JSON only." in protocol


def test_protocol_disallows_markdown():
    protocol = ToolProtocol().instructions()

    assert "Do not use Markdown code fences." in protocol


def test_protocol_restricts_tools():
    protocol = ToolProtocol().instructions()

    assert "Only request tools listed as available." in protocol


def test_protocol_build_includes_tools():
    protocol = ToolProtocol().build(
        "- calculator: Performs basic arithmetic calculations."
    )

    assert "Available tools:" in protocol
    assert "calculator" in protocol
    assert "basic arithmetic" in protocol


def test_protocol_build_without_tools_is_valid():
    protocol = ToolProtocol().build()

    assert "Available tools:" not in protocol
    assert "ELARA's reasoning brain" in protocol
