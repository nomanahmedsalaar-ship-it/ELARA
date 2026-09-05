from dataclasses import dataclass
from pathlib import Path

from .controller import BootstrapController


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
            return not bool(data.get("ready_for_command", False))
        except (OSError, ValueError, TypeError):
            return True

    def ensure_ready(
        self,
        device_name: str = "ELARA Phone",
        device_type: str = "phone",
        install_model: bool = False,
    ):
        if not self.needs_bootstrap():
            return None

        return self.controller.run(
            device_name=device_name,
            device_type=device_type,
            install_model=install_model,
        )
