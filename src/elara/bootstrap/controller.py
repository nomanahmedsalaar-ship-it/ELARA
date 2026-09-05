from dataclasses import dataclass

from .bootstrap import BootstrapOrchestrator, BootstrapResult
from .state import BootstrapState, BootstrapStateManager


@dataclass(frozen=True)
class BootstrapRun:
    result: BootstrapResult
    state: BootstrapState


class BootstrapController:
    def __init__(
        self,
        dependency_requirements: dict[str, str] | None = None,
        ollama_url: str = "http://127.0.0.1:11434",
        state_path: str = "data/bootstrap_state.json",
    ):
        self.orchestrator = BootstrapOrchestrator(
            dependency_requirements=dependency_requirements,
            ollama_url=ollama_url,
        )

        self.state_manager = BootstrapStateManager(
            state_path
        )

    def run(
        self,
        device_name: str = "ELARA Phone",
        device_type: str = "phone",
        install_model: bool = False,
    ) -> BootstrapRun:
        result = self.orchestrator.run(
            device_name=device_name,
            device_type=device_type,
            install_model=install_model,
        )

        state = self.state_manager.from_result(result)
        self.state_manager.save(state)

        return BootstrapRun(
            result=result,
            state=state,
        )

    def is_ready(self) -> bool:
        return self.state_manager.is_ready()
