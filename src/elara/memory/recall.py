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

    # Specific fact recall: (pattern, memory search keyword)
    FACT_PATTERNS = (
        ("what is my name", "name"),
        ("what's my name", "name"),
        ("what is my name?", "name"),
        ("mera naam kya hai", "name"),
        ("my name kya hai", "name"),
        ("mera naam yaad hai", "name"),
        ("what is my favorite programming language", "favorite programming language"),
        ("what's my favorite programming language", "favorite programming language"),
        ("aapka naam kya hai", "identity"),
        ("what is your name", "identity"),
        ("apka naam kya hai", "identity"),
    )

    def detect(self, message: str) -> MemoryRecallIntent | None:
        normalized = " ".join(message.strip().lower().split())

        if not normalized:
            return None

        for pattern in self.PROFILE_PATTERNS:
            if normalized == pattern or normalized.startswith(pattern + "?"):
                return MemoryRecallIntent(kind="profile")

        for pattern, keyword in self.FACT_PATTERNS:
            if normalized == pattern or normalized.startswith(pattern):
                return MemoryRecallIntent(kind=f"fact:{keyword}")

        return None
