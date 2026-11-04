from dataclasses import dataclass


@dataclass(frozen=True)
class MemoryRecallIntent:
    kind: str


class MemoryRecallIntentDetector:
    PROFILE_PATTERNS = (
        "what do you remember about me",
        "what do you know about me",
        "what do you remember about myself",
        "tell me what you remember about me",
        "tell me what you know about me",
    )

    def detect(self, message: str) -> MemoryRecallIntent | None:
        normalized = " ".join(message.strip().lower().split())

        if not normalized:
            return None

        for pattern in self.PROFILE_PATTERNS:
            if normalized == pattern or normalized.startswith(pattern + "?"):
                return MemoryRecallIntent(kind="profile")

        return None
