from elara.memory import Memory, MemoryStore


class MemoryRetriever:
    STOP_WORDS = {
        "a",
        "an",
        "and",
        "are",
        "am",
        "be",
        "been",
        "but",
        "by",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "what",
        "when",
        "where",
        "who",
        "why",
        "with",
        "you",
    }

    MAX_RESULTS = 8

    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def search(self, query: str) -> list[Memory]:
        query_tokens = self._tokens(query)

        if not query_tokens:
            return []

        scored: list[tuple[int, Memory]] = []
        seen: set[str] = set()

        for memory in self.store.all():
            if memory.content in seen:
                continue

            memory_tokens = self._tokens(memory.content)
            score = len(query_tokens & memory_tokens)

            if score > 0:
                scored.append((score, memory))
                seen.add(memory.content)

        scored.sort(key=lambda item: item[0], reverse=True)

        return [
            memory
            for _, memory in scored[: self.MAX_RESULTS]
        ]

    @classmethod
    def _tokens(cls, text: str) -> set[str]:
        tokens = {
            token.strip(".,!?;:'\"()[]{}").lower()
            for token in text.split()
            if token.strip(".,!?;:'\"()[]{}")
        }

        return tokens - cls.STOP_WORDS
