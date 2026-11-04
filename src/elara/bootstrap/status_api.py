from pathlib import Path

from fastapi import FastAPI

from .status import BootstrapStatusService


class BootstrapStatusRouter:
    def __init__(self, state_path):
        self.state_path = Path(state_path)
        self.service = BootstrapStatusService(self.state_path)
        self.app = FastAPI(title="ELARA Bootstrap Status API")

        self.app.add_api_route(
            "/bootstrap/status",
            self.status,
            methods=["GET"],
        )

    def status(self):
        status = self.service.get_status()

        return {
            "exists": status.exists,
            "stage": status.stage,
            "success": status.success,
            "ready_for_command": status.ready_for_command,
            "error": status.error,
            "recovery_count": status.recovery_count,
            "recovery_exhausted": status.recovery_exhausted,
            "needs_recovery": self.service.needs_recovery(),
        }


def create_bootstrap_status_router(state_path="data/bootstrap_state.json"):
    return BootstrapStatusRouter(state_path)
