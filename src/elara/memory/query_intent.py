from dataclasses import dataclass


@dataclass(frozen=True)
class MemoryQueryIntent:
    kind: str


class MemoryQueryIntentDetector:
    PATTERNS = {
        "name": (
            "what is my name",
            "what's my name",
            "what do you call me",
            "what name did i tell you",
            "who am i",
        ),
        "preference": (
            "what is my favorite",
            "what's my favorite",
            "what do i like",
            "what are my preferences",
        ),
        "project": (
            "what am i building",
            "what project am i building",
            "what am i working on",
            "what project am i working on",
        ),
        "hobby": (
            "what are my hobbies",
            "what do i do for fun",
            "what do i enjoy",
        ),
        "profile": (
            "what do you remember about me",
            "what do you know about me",
            "tell me what you remember about me",
            "tell me what you know about me",
        ),
    }

    def detect(self, message: str) -> MemoryQueryIntent | None:
        normalized = " ".join(message.strip().lower().split())

        if not normalized:
            return None

        normalized = normalized.rstrip("?").strip()

        for kind, patterns in self.PATTERNS.items():
            for pattern in patterns:
                if normalized == pattern:
                    return MemoryQueryIntent(kind=kind)

        return None
