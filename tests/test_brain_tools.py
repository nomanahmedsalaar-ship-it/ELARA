from elara.brain import BrainRequest


def test_brain_request_supports_tool_context():
    request = BrainRequest(
        message="Calculate 2 + 2",
        tool_context="- calculator: Performs basic arithmetic calculations.",
    )

    assert request.tool_context == (
        "- calculator: Performs basic arithmetic calculations."
    )


def test_brain_request_defaults_to_empty_tool_context():
    request = BrainRequest(message="Hello")

    assert request.tool_context == ""
