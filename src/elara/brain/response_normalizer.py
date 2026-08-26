import json

from elara.brain import BrainResponse


def normalize_response(response: BrainResponse) -> BrainResponse:
    content = response.content.strip()

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return response

    if not isinstance(data, dict):
        return response

    if data.get("action") != "response":
        return response

    message = data.get("message")

    if not isinstance(message, str) or not message.strip():
        return response

    return BrainResponse(
        content=message.strip(),
        provider=response.provider,
    )
