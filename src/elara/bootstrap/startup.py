from dataclasses import dataclass

from .manager import BootstrapManager


@dataclass
class StartupResult:
    ready: bool
    bootstrapped: bool
    bootstrap_run: object = None


class BootstrapStartup:
    def __init__(self, manager: BootstrapManager):
        self.manager = manager

    def start(
        self,
        device_name: str = "ELARA Phone",
        device_type: str = "phone",
        install_model: bool = False,
    ) -> StartupResult:

        if not self.manager.needs_bootstrap():
            return StartupResult(
                ready=True,
                bootstrapped=False,
            )

        run = self.manager.ensure_ready(
            device_name=device_name,
            device_type=device_type,
            install_model=install_model,
        )

        if run is None:
            return StartupResult(
                ready=self.manager.needs_bootstrap() is False,
                bootstrapped=False,
            )

        return StartupResult(
            ready=bool(run.state.ready_for_command),
            bootstrapped=True,
            bootstrap_run=run,
        )
