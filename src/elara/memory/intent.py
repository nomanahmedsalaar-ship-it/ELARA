from dataclasses import dataclass


@dataclass(frozen=True)
class MemoryIntent:
    content: str
    memory_type: str = "semantic"
    category: str = "profile"


class MemoryIntentDetector:
    PREFIXES = (
        "please remember that ",
        "please remember ",
        "remember that ",
        "remember ",
    )

    CATEGORY_PREFIXES = (
        ("name", ("my name is ",)),
        (
            "preference",
            (
                "my favorite ",
                "i like ",
                "i love ",
                "i prefer ",
            ),
        ),
        (
            "project",
            (
                "i am building ",
                "i'm building ",
                "i am working on ",
                "i'm working on ",
            ),
        ),
        (
            "hobby",
            (
                "my hobbies are ",
                "my hobby is ",
                "i enjoy ",
            ),
        ),
    )

    FACT_PREFIXES = (
        "my name is ",
        "i am ",
        "i'm ",
        "i live in ",
        "i like ",
        "i love ",
        "i prefer ",
        "my favorite ",
        "my hobbies are ",
        "my hobby is ",
        "i enjoy ",
    )

    def detect(self, message: str) -> MemoryIntent | None:
        normalized = message.strip()

        if not normalized:
            return None

        lowered = normalized.lower()

        for prefix in self.PREFIXES:
            if lowered.startswith(prefix):
                content = normalized[len(prefix):].strip()

                if not content:
                    return None

                return MemoryIntent(
                    content=content,
                    memory_type="semantic",
                    category=self._detect_category(content),
                )

        for prefix in self.FACT_PREFIXES:
            if lowered.startswith(prefix):
                return MemoryIntent(
                    content=normalized,
                    memory_type="semantic",
                    category=self._detect_category(normalized),
                )

        return None

    @classmethod
    def _detect_category(cls, content: str) -> str:
        lowered = content.strip().lower()

        for category, prefixes in cls.CATEGORY_PREFIXES:
            if any(lowered.startswith(prefix) for prefix in prefixes):
                return category

        return "profile"


