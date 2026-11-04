from elara.brain import BrainResponse
from elara.brain.response_normalizer import normalize_response


def test_normalizer_handles_plain_response():
    response = BrainResponse(
        content="Hello Noman",
        provider="test",
    )

    result = normalize_response(response)

    assert result.content == "Hello Noman"
    assert result.provider == "test"


def test_normalizer_handles_json_response():
    response = BrainResponse(
        content='{"action":"response","message":"Python"}',
        provider="test",
    )

    result = normalize_response(response)

    assert result.content == "Python"


def test_normalizer_extracts_json_from_explanatory_text():
    response = BrainResponse(
        content=(
            "Based on the MEMORY CONFIRMATION RULE, I will confirm "
            "that the memory has been saved successfully.\n\n"
            '{"action":"response","message":"Memory confirmed: '
            'my favorite programming language is Python."}'
        ),
        provider="ollama",
    )

    result = normalize_response(response)

    assert (
        result.content
        == "Memory confirmed: my favorite programming language is Python."
    )
    assert result.provider == "ollama"


def test_normalizer_handles_fenced_json():
    response = BrainResponse(
        content=(
            "```json\n"
            '{"action":"response","message":"Python"}'
            "\n```"
        ),
        provider="test",
    )

    result = normalize_response(response)

    assert result.content == "Python"
