from pathlib import Path
from typing import Callable

from fastapi import FastAPI
from pydantic import BaseModel

from .controller import BootstrapController
from .recovery import BootstrapRecovery


class RecoveryRequest(BaseModel):
    device_name: str = "ELARA Phone"
    device_type: str = "phone"
    install_model: bool = False


class BootstrapRecoveryRouter:
    def __init__(
        self,
        recovery_factory: Callable = BootstrapRecovery,
        state_path="data/bootstrap_state.json",
        ollama_url="http://127.0.0.1:11434",
        magnitude_url="http://127.0.0.1:11435",
    ):
        self.app = FastAPI(title="ELARA Bootstrap Recovery API")

        if recovery_factory is BootstrapRecovery:
            controller = BootstrapController(
                ollama_url=ollama_url,
                magnitude_url=magnitude_url,
                state_path=state_path,
            )
            self.recovery = recovery_factory(
                controller=controller,
                state_path=state_path,
            )
        else:
            self.recovery = recovery_factory()

        self.app.add_api_route(
            "/bootstrap/recover",
            self.recover,
            methods=["POST"],
        )

    def recover(self, request: RecoveryRequest):
        result = self.recovery.recover(
            device_name=request.device_name,
            device_type=request.device_type,
            install_model=request.install_model,
        )

        ready = False

        if result.bootstrap_run is not None:
            ready = bool(
                result.bootstrap_run.state.ready_for_command
            )

        return {
            "recovered": result.recovered,
            "ready_for_command": ready,
            "error": result.error,
        }


def create_bootstrap_recovery_router(
    recovery_factory=BootstrapRecovery,
    state_path="data/bootstrap_state.json",
    ollama_url="http://127.0.0.1:11434",
    magnitude_url="http://127.0.0.1:11435",
):
    return BootstrapRecoveryRouter(
        recovery_factory=recovery_factory,
        state_path=Path(state_path),
        ollama_url=ollama_url,
        magnitude_url=magnitude_url,
    )
