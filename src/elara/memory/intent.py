from dataclasses import dataclass


@dataclass(frozen=True)
class MemoryIntent:
    content: str
    memory_type: str = "semantic"


class MemoryIntentDetector:
    PREFIXES = (
        "please remember that ",
        "please remember ",
        "remember that ",
        "remember ",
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
                )

        for prefix in self.FACT_PREFIXES:
            if lowered.startswith(prefix):
                content = normalized.strip()

                if not content:
                    return None

                return MemoryIntent(
                    content=content,
                    memory_type="semantic",
                )

        return None
