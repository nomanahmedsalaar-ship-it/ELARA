import json

from elara.brain import BrainRequest
from elara.config import ElaraSettings
from elara.providers.magnitude import MagnitudeProvider


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def read(self) -> bytes:
        return self.payload


def test_magnitude_provider_uses_configured_endpoint(monkeypatch) -> None:
    captured = {}
    payload = json.dumps({
        "choices": [{"message": {"content": "Magnitude response"}}],
    }).encode()

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        return FakeResponse(payload)

    monkeypatch.setattr("elara.providers.magnitude.urlopen", fake_urlopen)
    settings = ElaraSettings(
        magnitude_url="http://192.168.1.3:9000",
        default_model="test-model",
        ollama_timeout=45,
    )

    response = MagnitudeProvider(settings).generate(BrainRequest(message="hello"))

    assert response.content == "Magnitude response"
    assert response.provider == "magnitude"
    assert captured["url"] == "http://192.168.1.3:9000/v1/chat/completions"
    assert captured["timeout"] == 45
