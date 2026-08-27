from elara.context import ContextEngine, ContextSnapshot


def test_context_engine_builds_snapshot():
    engine = ContextEngine()

    context = engine.build(
        message="  Hello ELARA  ",
        memory_context="  - user likes Python  ",
        tool_context="  - calculator  ",
        tool_protocol="  Return JSON only.  ",
    )

    assert isinstance(context, ContextSnapshot)
    assert context.message == "Hello ELARA"
    assert context.memory_context == "- user likes Python"
    assert context.tool_context == "- calculator"
    assert context.tool_protocol == "Return JSON only."


def test_context_engine_builds_brain_request():
    engine = ContextEngine()

    request = engine.build_request(
        message="Calculate 2 + 2",
        memory_context="- user likes concise answers",
        tool_context="- calculator",
        tool_protocol="Return valid JSON only.",
    )

    assert request.message == "Calculate 2 + 2"
    assert request.memory_context == "- user likes concise answers"
    assert request.tool_context == "- calculator"
    assert request.tool_protocol == "Return valid JSON only."


def test_context_engine_handles_empty_optional_context():
    engine = ContextEngine()

    context = engine.build("Hello")

    assert context.message == "Hello"
    assert context.memory_context == ""
    assert context.tool_context == ""
    assert context.tool_protocol == ""
