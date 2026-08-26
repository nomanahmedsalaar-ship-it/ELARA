from pathlib import Path

from elara.brain import BrainProvider, BrainRequest, BrainResponse
from elara.config import ElaraSettings
from elara.identity import ElaraIdentity
from elara.logging import get_logger
from elara.memory import MemoryRetriever, MemoryStore
from elara.memory.writer import MemoryWriter
from elara.personality import ElaraPersonality
from elara.state import StateManager


class ElaraCore:
    def __init__(
        self,
        identity: ElaraIdentity | None = None,
        personality: ElaraPersonality | None = None,
        settings: ElaraSettings | None = None,
        state_manager: StateManager | None = None,
        brain: BrainProvider | None = None,
        memory: MemoryStore | None = None,
        memory_retriever: MemoryRetriever | None = None,
        memory_path: str | Path | None = None,
    ) -> None:
        self.identity = identity or ElaraIdentity()
        self.personality = personality or ElaraPersonality()
        self.settings = settings or ElaraSettings.from_environment()
        self.state_manager = state_manager or StateManager()
        self.brain = brain

        self.memory = memory or MemoryStore(
            path=memory_path or self.settings.memory_path
        )

        self.memory_retriever = (
            memory_retriever or MemoryRetriever(self.memory)
        )

        self.memory_writer = MemoryWriter(self.memory)

        self.logger = get_logger("elara.core")

    @property
    def online(self) -> bool:
        return self.state_manager.state.online

    def start(self) -> None:
        if self.online:
            self.logger.warning("ELARA is already online")
            return

        self.logger.info("ELARA INITIALIZING...")
        self.logger.info("Identity loaded: %s", self.identity.name)
        self.logger.info("Creator: %s", self.identity.creator)
        self.logger.info("Role: %s", self.identity.role)
        self.logger.info("Environment: %s", self.settings.environment)

        self.state_manager.set_online()

        self.logger.info("State: ONLINE")
        self.logger.info("ELARA ONLINE")

    def stop(self) -> None:
        if not self.online:
            self.logger.warning("ELARA is already offline")
            return

        self.state_manager.set_offline()
        self.logger.info("ELARA OFFLINE")

    def remember(
        self,
        content: str,
        memory_type: str = "long_term",
    ) -> None:
        self.memory_writer.save(
            content=content,
            memory_type=memory_type,
        )

        self.logger.info(
            "Memory saved: type=%s",
            memory_type,
        )

    def process(self, message: str) -> BrainResponse:
        if not message.strip():
            raise ValueError("Message cannot be empty")

        if self.brain is None:
            raise RuntimeError("No brain provider configured")

        memories = self.memory_retriever.search(message)

        memory_context = "\n".join(
            f"- {memory.content}"
            for memory in memories
        )

        request = BrainRequest(
            message=message,
            memory_context=memory_context,
        )

        self.logger.info(
            "Processing message with %d relevant memories",
            len(memories),
        )

        return self.brain.generate(request)
