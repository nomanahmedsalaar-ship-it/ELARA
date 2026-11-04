from elara.context import ContextEngine, ContextSnapshot
from elara.execution import ExecutionFeedback, ExecutionStatus
from elara.identity import ElaraIdentity
from elara.personality import ElaraPersonality
from elara.state import ElaraState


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
    assert context.identity_context == ""
    assert context.personality_context == ""
    assert context.state_context == ""


def test_context_engine_includes_identity():
    engine = ContextEngine()
    identity = ElaraIdentity()

    context = engine.build(
        "Who are you?",
        identity=identity,
    )

    assert "ELARA" in context.identity_context
    assert "Noman" in context.identity_context
    assert "Personal AI Operating Layer" in context.identity_context


def test_context_engine_includes_personality():
    engine = ContextEngine()
    personality = ElaraPersonality()

    context = engine.build(
        "How should you respond?",
        personality=personality,
    )

    assert "Tone: calm" in context.personality_context
    assert "Communication: clear" in context.personality_context
    assert "Verbosity: concise" in context.personality_context


def test_context_engine_includes_state():
    engine = ContextEngine()
    state = ElaraState(
        online=True,
        mode="online",
        active_task="testing",
    )

    context = engine.build(
        "What are you doing?",
        state=state,
    )

    assert "Online: True" in context.state_context
    assert "Mode: online" in context.state_context
    assert "Active task: testing" in context.state_context


def test_context_engine_builds_request_with_all_context():
    engine = ContextEngine()

    request = engine.build_request(
        message="Hello ELARA",
        memory_context="- memory",
        tool_context="- calculator",
        tool_protocol="Return JSON only.",
        identity=ElaraIdentity(),
        personality=ElaraPersonality(),
        state=ElaraState(online=True, mode="online"),
    )

    assert request.message == "Hello ELARA"
    assert request.memory_context == "- memory"
    assert request.tool_context == "- calculator"
    assert request.tool_protocol == "Return JSON only."
    assert "ELARA" in request.identity_context
    assert "Noman" in request.identity_context
    assert "Tone: calm" in request.personality_context
    assert "Communication: clear" in request.personality_context
    assert "Online: True" in request.state_context
    assert "Mode: online" in request.state_context


def test_context_engine_preserves_execution_feedback():
    engine = ContextEngine()
    feedback = ExecutionFeedback(
        success=False,
        status=ExecutionStatus.FAILED,
        current_step_id="calculate",
        error="bad input",
    )

    context = engine.build(
        "Continue",
        execution_feedback=feedback,
    )
    request = engine.build_request(
        "Continue",
        execution_feedback=feedback,
    )

    assert context.execution_feedback is feedback
    assert request.execution_feedback is feedback
