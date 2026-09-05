from dataclasses import dataclass
from pathlib import Path
import json

from .controller import BootstrapController
from .status import BootstrapStatusService


@dataclass
class RecoveryResult:
    recovered: bool
    bootstrap_run: object = None
    error: str | None = None


class BootstrapRecovery:
    def __init__(
        self,
        controller: BootstrapController,
        state_path="data/bootstrap_state.json",
    ):
        self.controller = controller
        self.state_path = Path(state_path)
        self.status_service = BootstrapStatusService(state_path)

    def recover(
        self,
        device_name="ELARA Phone",
        device_type="phone",
        install_model=False,
    ) -> RecoveryResult:

        if not self.status_service.needs_recovery():
            return RecoveryResult(
                recovered=False,
                error="Recovery is not required.",
            )

        try:
            if self.state_path.exists():
                backup_path = self.state_path.with_suffix(
                    self.state_path.suffix + ".recovery"
                )
                self.state_path.replace(backup_path)

            run = self.controller.run(
                device_name=device_name,
                device_type=device_type,
                install_model=install_model,
            )

            if run.state.ready_for_command:
                return RecoveryResult(
                    recovered=True,
                    bootstrap_run=run,
                )

            return RecoveryResult(
                recovered=False,
                bootstrap_run=run,
                error=run.result.error or "Bootstrap recovery failed.",
            )

        except (OSError, ValueError, TypeError) as exc:
            return RecoveryResult(
                recovered=False,
                error=str(exc),
            )
