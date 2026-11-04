from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.providers.ollama import OllamaProvider


def test_ollama_includes_tool_protocol_in_prompt(monkeypatch):
    captured = {}

    class FakeResponse:
        def read(self):
            return b'{"response":"ok"}'

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        captured["body"] = request.data
        return FakeResponse()

    monkeypatch.setattr(
        "elara.providers.ollama.urlopen",
        fake_urlopen,
    )

    settings = ElaraSettings(
        default_model="test-model",
        ollama_url="http://localhost:11434",
    )

    provider = OllamaProvider(settings)

    provider.generate(
        BrainRequest(
            message="Calculate 2 + 2",
            tool_context="- calculator: arithmetic",
            tool_protocol="Return valid JSON only.",
        )
    )

    assert "Return valid JSON only." in captured["body"].decode()
    assert "Calculate 2 + 2" in captured["body"].decode()
