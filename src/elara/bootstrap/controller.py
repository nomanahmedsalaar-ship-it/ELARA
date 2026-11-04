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
        magnitude_url: str = "http://127.0.0.1:11435",
        default_model: str | None = None,
        state_path: str = "data/bootstrap_state.json",
    ):
        self.orchestrator = BootstrapOrchestrator(
            dependency_requirements=dependency_requirements,
            ollama_url=ollama_url,
            magnitude_url=magnitude_url,
            default_model=default_model,
        )

        self.state_manager = BootstrapStateManager(
            state_path
        )

    def run(
        self,
        device_name: str = "ELARA Phone",
        device_type: str = "phone",
        install_model: bool = False,
        provision_dependencies: bool = False,
        resume_stage: str | None = None,
    ) -> BootstrapRun:
        # The orchestrator owns stage transitions.  Sharing this manager keeps
        # its atomic reached/completed/failure updates in the configured file.
        if hasattr(self.orchestrator, "state_manager"):
            self.orchestrator.state_manager = self.state_manager

        result = self.orchestrator.run(
            device_name=device_name,
            device_type=device_type,
            install_model=install_model,
            provision_dependencies=provision_dependencies,
            resume_stage=resume_stage,
            checkpoint_callback=None,
        )

        previous = self.state_manager.load()

        state = self.state_manager.from_result(
            result,
            previous=previous,
        )

        self.state_manager.save(state)

        return BootstrapRun(
            result=result,
            state=state,
        )

    def is_ready(self) -> bool:
        return self.state_manager.is_ready()
