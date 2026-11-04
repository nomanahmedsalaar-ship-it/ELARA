from elara.brain import BrainRequest


def test_brain_request_supports_tool_protocol():
    request = BrainRequest(
        message="Calculate 5 + 5",
        tool_protocol="Return valid JSON only.",
    )

    assert request.tool_protocol == "Return valid JSON only."


def test_brain_request_defaults_to_empty_tool_protocol():
    request = BrainRequest(message="Hello")

    assert request.tool_protocol == ""
