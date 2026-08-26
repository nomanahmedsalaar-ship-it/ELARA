from elara.brain import BrainProvider, BrainRequest, BrainResponse


class TestProvider(BrainProvider):
    def generate(self, request: BrainRequest) -> BrainResponse:
        return BrainResponse(
            content=f"Echo: {request.message}",
            provider="test",
        )


def test_brain_provider_generates_response() -> None:
    provider = TestProvider()

    response = provider.generate(
        BrainRequest(message="Hello ELARA")
    )

    assert response.content == "Echo: Hello ELARA"
    assert response.provider == "test"


def test_brain_request_preserves_memory_context() -> None:
    request = BrainRequest(
        message="What am I building?",
        memory_context="- Noman is building ELARA.",
    )

    assert request.message == "What am I building?"
    assert request.memory_context == "- Noman is building ELARA."
