from dataclasses import dataclass
from pathlib import Path

from .controller import BootstrapController
from .state import BootstrapStateManager


@dataclass
class BootstrapManager:
    controller: BootstrapController
    state_path: str = "data/bootstrap_state.json"

    def needs_bootstrap(self) -> bool:
        path = Path(self.state_path)

        if not path.exists():
            return True

        try:
            import json

            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return True

        if not data.get("ready_for_command", False):
            # A terminally exhausted bootstrap is not re-bootstrapped;
            # it stays in the FAILED terminal state until the state
            # file is reset manually.
            return not data.get("recovery_exhausted", False)

        return False

    def ensure_ready(
        self,
        device_name: str = "ELARA Phone",
        device_type: str = "phone",
        install_model: bool = False,
    ):
        if not self.needs_bootstrap():
            return None

        state_manager = BootstrapStateManager(
            self.state_path
        )

        state = state_manager.load()
        resume_stage = None

        if state is not None:
            next_stage = state_manager.next_stage(state)

            if next_stage is not None:
                resume_stage = next_stage.value

        kwargs = {
            "device_name": device_name,
            "device_type": device_type,
            "install_model": install_model,
        }

        if resume_stage is not None:
            kwargs["resume_stage"] = resume_stage

        return self.controller.run(**kwargs)
