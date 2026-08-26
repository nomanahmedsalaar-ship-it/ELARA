from elara.config import ElaraSettings
from elara.identity import ElaraIdentity
from elara.logging import get_logger
from elara.state import StateManager


class ElaraCore:
    def __init__(
        self,
        identity: ElaraIdentity | None = None,
        state_manager: StateManager | None = None,
        settings: ElaraSettings | None = None,
    ) -> None:
        self.identity = identity or ElaraIdentity()
        self.state_manager = state_manager or StateManager()
        self.settings = settings or ElaraSettings.from_environment()
        self.logger = get_logger("elara.core")

    @property
    def online(self) -> bool:
        return self.state_manager.state.online

    def start(self) -> None:
        if self.online:
            self.logger.warning("ELARA is already online")
            return

        self.logger.info("ELARA INITIALIZING...")

        self.state_manager.set_online()

        self.logger.info("Identity loaded: %s", self.identity.name)
        self.logger.info("Creator: %s", self.identity.creator)
        self.logger.info("Role: %s", self.identity.role)
        self.logger.info("Environment: %s", self.settings.environment)
        self.logger.info("State: ONLINE")
        self.logger.info("ELARA ONLINE")

    def stop(self) -> None:
        if not self.online:
            self.logger.warning("ELARA is already offline")
            return

        self.state_manager.set_offline()
        self.logger.info("ELARA OFFLINE")
