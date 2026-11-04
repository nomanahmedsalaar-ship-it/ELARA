from elara.memory import MemoryStore
from elara.memory.profile import MemoryProfile
from elara.memory.profile_formatter import MemoryProfileFormatter


class MemoryProfileService:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store
        self.formatter = MemoryProfileFormatter()

    def build(self) -> MemoryProfile:
        return MemoryProfile.from_memories(
            self.store.all()
        )

    def recall(self) -> str:
        profile = self.build()
        return self.formatter.format(profile)

