from dataclasses import dataclass
from pathlib import Path
import json
import shutil

from .controller import BootstrapController
from .state import BootstrapStateManager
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

        # If the state already marks recovery as exhausted, don't retry.
        # Corrupt state (JSONDecodeError) is not exhausted; the fresh
        # bootstrap below handles it.
        state_manager = BootstrapStateManager(self.state_path)
        try:
            state = state_manager.load()
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            state = None
        if state is not None and state.recovery_exhausted:
            return RecoveryResult(
                recovered=False,
                error=(
                    f"Bootstrap recovery exhausted after "
                    f"{state.recovery_count} failed attempts. "
                    f"Delete the state file ({self.state_path}) "
                    f"to start fresh, or fix the underlying error: "
                    f"{state.error}"
                ),
            )

        try:
            if self.state_path.exists():
                backup_path = self.state_path.with_suffix(
                    self.state_path.suffix + ".recovery"
                )
                # Keep the active state in place: it contains the completed
                # stages needed to restart at the correct operation.
                shutil.copy2(self.state_path, backup_path)

            resume_stage = None
            try:
                state_manager = BootstrapStateManager(self.state_path)
                state = state_manager.load()
                if state is not None:
                    next_stage = state_manager.next_stage(state)
                    if next_stage is not None:
                        resume_stage = next_stage.value
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                # A fresh bootstrap is appropriate for corrupt state; the
                # backup remains available for diagnosis.
                pass

            kwargs = {
                "device_name": device_name,
                "device_type": device_type,
                "install_model": install_model,
            }
            if resume_stage is not None:
                kwargs["resume_stage"] = resume_stage

            run = self.controller.run(**kwargs)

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
