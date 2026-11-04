from dataclasses import dataclass
from enum import Enum

from .configurator import BootstrapConfig, Configurator
from .dependencies import (
    DependencyAuditor,
    DependencyProvisioner,
    DependencyStatus,
)
from .environment import EnvironmentDetector, EnvironmentProfile
from .hardware import HardwareDetector, HardwareProfile
from .installer import ModelInstaller, ModelStatus
from .models import ModelRecommendation, ModelSelector
from .pairing import DevicePairing, DeviceRegistration
from .self_test import BootstrapSelfTester, SelfTestReport
from elara.config import ElaraSettings


class BootstrapStage(str, Enum):
    NOT_STARTED = "not_started"
    ENVIRONMENT = "environment"
    HARDWARE = "hardware"
    DEPENDENCIES = "dependencies"
    MODEL_SELECTION = "model_selection"
    MODEL_INSTALLATION = "model_installation"
    CONFIGURATION = "configuration"
    SELF_TEST = "self_test"
    PAIRING = "pairing"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True)
class BootstrapResult:
    stage: BootstrapStage
    success: bool
    environment: EnvironmentProfile | None = None
    hardware: HardwareProfile | None = None
    dependencies: tuple[DependencyStatus, ...] = ()
    model: ModelRecommendation | None = None
    model_status: ModelStatus | None = None
    config: BootstrapConfig | None = None
    self_test: SelfTestReport | None = None
    device: DeviceRegistration | None = None
    pairing_token: str | None = None
    error: str | None = None


class BootstrapOrchestrator:
    def __init__(
        self,
        dependency_requirements: dict[str, str] | None = None,
        ollama_url: str = "http://127.0.0.1:11434",
        magnitude_url: str = "http://127.0.0.1:11435",
        default_model: str | None = None,
    ):
        self.environment_detector = EnvironmentDetector()
        self.hardware_detector = HardwareDetector()
        self.dependency_auditor = DependencyAuditor(
            dependency_requirements
        )
        self.dependency_provisioner = DependencyProvisioner(
            self.dependency_auditor
        )
        self.model_selector = ModelSelector()
        self.model_installer = ModelInstaller(ollama_url, magnitude_url)
        self.default_model = (
            ElaraSettings.from_environment().default_model
            if default_model is None
            else default_model
        ).strip()
        self.configurator = Configurator()
        self.self_tester = BootstrapSelfTester()
        self.device_pairing = DevicePairing()

        from .state import BootstrapStateManager

        self.state_manager = BootstrapStateManager()
        self.checkpoint_callback = None

    def run(
        self,
        device_name: str = "ELARA Phone",
        device_type: str = "phone",
        install_model: bool = False,
        provision_dependencies: bool = False,
        resume_stage: str | None = None,
        checkpoint_callback=None,
    ) -> BootstrapResult:
        current_stage = BootstrapStage.NOT_STARTED

        def failure(
            stage: BootstrapStage,
            error: str | None,
            **values,
        ) -> BootstrapResult:
            self.state_manager.record_failure(stage, error)
            return BootstrapResult(
                stage=stage,
                success=False,
                error=error,
                **values,
            )

        try:
            if checkpoint_callback is not None:
                self.checkpoint_callback = checkpoint_callback

            resume = None

            if resume_stage is not None:
                try:
                    resume = BootstrapStage(resume_stage)
                except ValueError:
                    return failure(
                        BootstrapStage.FAILED,
                        f"Invalid resume stage: {resume_stage}",
                    )

                if resume in (
                    BootstrapStage.NOT_STARTED,
                    BootstrapStage.FAILED,
                    BootstrapStage.READY,
                ):
                    return failure(
                        BootstrapStage.FAILED,
                        f"Invalid resume stage: {resume_stage}",
                    )

            def checkpoint(stage: BootstrapStage) -> None:
                nonlocal current_stage
                current_stage = stage
                self.state_manager.record_stage(stage)
                if self.checkpoint_callback is not None:
                    self.checkpoint_callback(stage)

            def complete(stage: BootstrapStage) -> None:
                self.state_manager.complete_stage(stage)

            def should_run(stage: BootstrapStage) -> bool:
                if resume is None:
                    return True

                stages = list(BootstrapStage)
                return stages.index(stage) >= stages.index(resume)

            current_stage = BootstrapStage.ENVIRONMENT
            if should_run(BootstrapStage.ENVIRONMENT):
                checkpoint(BootstrapStage.ENVIRONMENT)
            environment = self.environment_detector.detect()
            complete(BootstrapStage.ENVIRONMENT)

            current_stage = BootstrapStage.HARDWARE
            if should_run(BootstrapStage.HARDWARE):
                checkpoint(BootstrapStage.HARDWARE)
            hardware = self.hardware_detector.detect()
            complete(BootstrapStage.HARDWARE)

            current_stage = BootstrapStage.DEPENDENCIES
            if should_run(BootstrapStage.DEPENDENCIES):
                checkpoint(BootstrapStage.DEPENDENCIES)
            dependencies = tuple(
                self.dependency_auditor.audit()
            )
            if not all(
                item.available and item.compatible
                for item in dependencies
            ):
                if provision_dependencies:
                    provision = self.dependency_provisioner.provision()
                    dependencies = provision.statuses
                    if not provision.success:
                        return failure(
                            BootstrapStage.DEPENDENCIES,
                            provision.error or "Dependency provisioning failed",
                            environment=environment,
                            hardware=hardware,
                            dependencies=dependencies,
                        )

            if not all(
                item.available and item.compatible
                for item in dependencies
            ):
                return failure(
                    BootstrapStage.DEPENDENCIES,
                    "Required dependencies are missing",
                    environment=environment,
                    hardware=hardware,
                    dependencies=dependencies,
                )
            complete(BootstrapStage.DEPENDENCIES)

            current_stage = BootstrapStage.MODEL_SELECTION
            if should_run(BootstrapStage.MODEL_SELECTION):
                checkpoint(BootstrapStage.MODEL_SELECTION)
            inventory = self.model_installer.discover_models()
            model = self.model_selector.select(
                hardware,
                preferred_model=self.default_model,
                installed_models=inventory.models,
            )
            complete(BootstrapStage.MODEL_SELECTION)

            current_stage = BootstrapStage.MODEL_INSTALLATION
            if should_run(BootstrapStage.MODEL_INSTALLATION):
                checkpoint(BootstrapStage.MODEL_INSTALLATION)
            model_status = self.model_installer.check(model)

            if not model_status.installed:
                if not install_model:
                    return failure(
                        BootstrapStage.MODEL_INSTALLATION,
                        (
                            "Selected model is not installed. "
                            "Run bootstrap with install_model=True."
                        ),
                        environment=environment,
                        hardware=hardware,
                        dependencies=dependencies,
                        model=model,
                        model_status=model_status,
                    )

                model_status = self.model_installer.install(model)

                if not model_status.installed:
                    return failure(
                        BootstrapStage.MODEL_INSTALLATION,
                        model_status.error or "Model installation failed",
                        environment=environment,
                        hardware=hardware,
                        dependencies=dependencies,
                        model=model,
                        model_status=model_status,
                    )

            complete(BootstrapStage.MODEL_INSTALLATION)

            current_stage = BootstrapStage.CONFIGURATION
            if should_run(BootstrapStage.CONFIGURATION):
                checkpoint(BootstrapStage.CONFIGURATION)
            config = self.configurator.build(
                environment=environment,
                hardware=hardware,
                model=model,
                ollama_url=self.model_installer.ollama_url,
                magnitude_url=self.model_installer.magnitude_url,
            )

            complete(BootstrapStage.CONFIGURATION)

            current_stage = BootstrapStage.SELF_TEST
            if should_run(BootstrapStage.SELF_TEST):
                checkpoint(BootstrapStage.SELF_TEST)
            self_test = self.self_tester.run()

            if not self_test.passed:
                return failure(
                    BootstrapStage.SELF_TEST,
                    "Bootstrap self-test failed",
                    environment=environment,
                    hardware=hardware,
                    dependencies=dependencies,
                    model=model,
                    model_status=model_status,
                    config=config,
                    self_test=self_test,
                )
            complete(BootstrapStage.SELF_TEST)

            current_stage = BootstrapStage.PAIRING
            if should_run(BootstrapStage.PAIRING):
                checkpoint(BootstrapStage.PAIRING)

            device, pairing_token = (
                self.device_pairing.register_device(
                    device_name=device_name,
                    device_type=device_type,
                )
            )
            complete(BootstrapStage.PAIRING)

            current_stage = BootstrapStage.READY
            self.state_manager.complete_stage(BootstrapStage.READY)

            return BootstrapResult(
                stage=BootstrapStage.READY,
                success=True,
                environment=environment,
                hardware=hardware,
                dependencies=dependencies,
                model=model,
                model_status=model_status,
                config=config,
                self_test=self_test,
                device=device,
                pairing_token=pairing_token,
            )

        except Exception as exc:
            return failure(current_stage, str(exc))
