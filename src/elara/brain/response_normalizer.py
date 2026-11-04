import json
import re

from elara.brain import BrainResponse


def _extract_json_object(content: str) -> dict | None:
    normalized = content.strip()

    if not normalized:
        return None

    candidates = [normalized]

    fenced = re.search(
        r"```(?:json)?\s*(\{.*?\})\s*```",
        normalized,
        re.DOTALL | re.IGNORECASE,
    )

    if fenced:
        candidates.insert(0, fenced.group(1))

    start = normalized.find("{")
    end = normalized.rfind("}")

    if start != -1 and end > start:
        candidates.append(normalized[start:end + 1])

    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue

        if isinstance(data, dict):
            return data

    return None


def normalize_response(response: BrainResponse) -> BrainResponse:
    content = response.content.strip()

    data = _extract_json_object(content)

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
