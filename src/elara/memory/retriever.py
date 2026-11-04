from elara.memory import Memory, MemoryStore
from elara.memory.query_intent import MemoryQueryIntent


class MemoryRetriever:
    STOP_WORDS = {
        "a", "an", "and", "are", "am", "be", "been", "but", "by",
        "do", "does", "for", "from", "how", "i", "in", "is", "it",
        "me", "of", "on", "or", "that", "the", "this", "was", "what",
        "when", "where", "who", "why", "with", "you",
    }

    RECALL_QUERIES = (
        "what do you remember about me",
        "what do you remember about me?",
        "what do you know about me",
        "what do you know about me?",
        "tell me what you remember about me",
        "tell me what you know about me",
        "who am i",
        "who am i?",
    )

    INTENT_CATEGORIES = {
        "name": "name",
        "preference": "preference",
        "project": "project",
        "hobby": "hobby",
    }

    MAX_RESULTS = 8

    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def search(self, query: str) -> list[Memory]:
        normalized_query = query.strip().lower()

        if not normalized_query:
            return []

        if self._is_recall_query(normalized_query):
            return self._all_unique_memories()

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
    def _is_recall_query(cls, query: str) -> bool:
        normalized = " ".join(query.split())
        return normalized in cls.RECALL_QUERIES

    def _all_unique_memories(self) -> list[Memory]:
        memories: list[Memory] = []
        seen: set[str] = set()

        for memory in self.store.all():
            if memory.content in seen:
                continue

            memories.append(memory)
            seen.add(memory.content)

        return memories[: self.MAX_RESULTS]

    def search_by_intent(
        self,
        intent: MemoryQueryIntent,
    ) -> list[Memory]:
        if intent.kind == "profile":
            return self.search_profile()

        category = self.INTENT_CATEGORIES.get(intent.kind)

        if category is None:
            return []

        return self.search_by_category(category)

    def search_by_category(self, category: str) -> list[Memory]:
        memories: list[Memory] = []
        seen: set[str] = set()

        for memory in self.store.all():
            if memory.category != category:
                continue

            if memory.content in seen:
                continue

            memories.append(memory)
            seen.add(memory.content)

        return memories[: self.MAX_RESULTS]

    def search_profile(self) -> list[Memory]:
        memories = self.store.all()

        unique: dict[str, Memory] = {}

        for memory in memories:
            if memory.content not in unique:
                unique[memory.content] = memory

        return list(unique.values())[: self.MAX_RESULTS]

    @classmethod
    def _tokens(cls, text: str) -> set[str]:
        tokens = {
            token.strip(".,!?;:'\"()[]{}").lower()
            for token in text.split()
            if token.strip(".,!?;:'\"()[]{}")
        }

        return tokens - cls.STOP_WORDS
