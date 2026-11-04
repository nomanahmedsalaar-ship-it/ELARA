from dataclasses import dataclass
import importlib


@dataclass(frozen=True)
class SelfTestResult:
    name: str
    passed: bool
    error: str | None = None


@dataclass(frozen=True)
class SelfTestReport:
    results: tuple[SelfTestResult, ...]

    @property
    def passed(self) -> bool:
        return all(result.passed for result in self.results)


class BootstrapSelfTester:
    def run(self) -> SelfTestReport:
        results = [
            self._test_python(),
            self._test_elara_import(),
            self._test_bootstrap_import(),
        ]

        return SelfTestReport(
            results=tuple(results),
        )

    @staticmethod
    def _test_python() -> SelfTestResult:
        try:
            import sys

            if sys.version_info < (3, 10):
                raise RuntimeError("Python 3.10 or newer is required")

            return SelfTestResult(
                name="python_runtime",
                passed=True,
            )
        except Exception as exc:
            return SelfTestResult(
                name="python_runtime",
                passed=False,
                error=str(exc),
            )

    @staticmethod
    def _test_elara_import() -> SelfTestResult:
        try:
            importlib.import_module("elara")

            return SelfTestResult(
                name="elara_import",
                passed=True,
            )
        except Exception as exc:
            return SelfTestResult(
                name="elara_import",
                passed=False,
                error=str(exc),
            )

    @staticmethod
    def _test_bootstrap_import() -> SelfTestResult:
        try:
            importlib.import_module("elara.bootstrap")

            return SelfTestResult(
                name="bootstrap_import",
                passed=True,
            )
        except Exception as exc:
            return SelfTestResult(
                name="bootstrap_import",
                passed=False,
                error=str(exc),
            )
