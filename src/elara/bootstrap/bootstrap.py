from dataclasses import dataclass
from enum import Enum

from .configurator import BootstrapConfig, Configurator
from .dependencies import DependencyAuditor, DependencyStatus
from .environment import EnvironmentDetector, EnvironmentProfile
from .hardware import HardwareDetector, HardwareProfile
from .installer import ModelInstaller, ModelStatus
from .models import ModelRecommendation, ModelSelector
from .pairing import DevicePairing, DeviceRegistration
from .self_test import BootstrapSelfTester, SelfTestReport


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
    ):
        self.environment_detector = EnvironmentDetector()
        self.hardware_detector = HardwareDetector()
        self.dependency_auditor = DependencyAuditor(
            dependency_requirements or {}
        )
        self.model_selector = ModelSelector()
        self.model_installer = ModelInstaller(ollama_url)
        self.configurator = Configurator()
        self.self_tester = BootstrapSelfTester()
        self.device_pairing = DevicePairing()
        self.checkpoint_callback = None

    def run(
        self,
        device_name: str = "ELARA Phone",
        device_type: str = "phone",
        install_model: bool = False,
        resume_stage: str | None = None,
        checkpoint_callback=None,
    ) -> BootstrapResult:
        try:
            if checkpoint_callback is not None:
                self.checkpoint_callback = checkpoint_callback

            environment = self.environment_detector.detect()

            if self.checkpoint_callback:
                self.checkpoint_callback(BootstrapStage.ENVIRONMENT)

            hardware = self.hardware_detector.detect()

            if self.checkpoint_callback:
                self.checkpoint_callback(BootstrapStage.HARDWARE)

            dependencies = tuple(
                self.dependency_auditor.audit()
            )

            if self.checkpoint_callback:
                self.checkpoint_callback(BootstrapStage.DEPENDENCIES)

            if not all(item.available for item in dependencies):
                return BootstrapResult(
                    stage=BootstrapStage.DEPENDENCIES,
                    success=False,
                    environment=environment,
                    hardware=hardware,
                    dependencies=dependencies,
                    error="Required dependencies are missing",
                )

            model = self.model_selector.select(hardware)

            if self.checkpoint_callback:
                self.checkpoint_callback(BootstrapStage.MODEL_SELECTION)

            model_status = self.model_installer.check(model)

            if not model_status.installed:
                if not install_model:
                    return BootstrapResult(
                        stage=BootstrapStage.MODEL_INSTALLATION,
                        success=False,
                        environment=environment,
                        hardware=hardware,
                        dependencies=dependencies,
                        model=model,
                        model_status=model_status,
                        error=(
                            "Selected model is not installed. "
                            "Run bootstrap with install_model=True."
                        ),
                    )

                model_status = self.model_installer.install(model)

                if not model_status.installed:
                    return BootstrapResult(
                        stage=BootstrapStage.MODEL_INSTALLATION,
                        success=False,
                        environment=environment,
                        hardware=hardware,
                        dependencies=dependencies,
                        model=model,
                        model_status=model_status,
                        error=model_status.error
                        or "Model installation failed",
                    )

            config = self.configurator.build(
                environment=environment,
                hardware=hardware,
                model=model,
                ollama_url=self.model_installer.ollama_url,
            )

            self_test = self.self_tester.run()

            if not self_test.passed:
                return BootstrapResult(
                    stage=BootstrapStage.SELF_TEST,
                    success=False,
                    environment=environment,
                    hardware=hardware,
                    dependencies=dependencies,
                    model=model,
                    model_status=model_status,
                    config=config,
                    self_test=self_test,
                    error="Bootstrap self-test failed",
                )

            device, pairing_token = (
                self.device_pairing.register_device(
                    device_name=device_name,
                    device_type=device_type,
                )
            )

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
            return BootstrapResult(
                stage=BootstrapStage.FAILED,
                success=False,
                error=str(exc),
            )
