from dataclasses import dataclass
import importlib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import subprocess
import sys
import tomllib

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version


@dataclass(frozen=True)
class DependencyStatus:
    name: str
    required: str
    installed: str | None
    available: bool
    compatible: bool
    error: str | None = None
    provisionable: bool = True
    extras: str = ""


@dataclass(frozen=True)
class ProvisionResult:
    success: bool
    statuses: tuple[DependencyStatus, ...]
    attempted: tuple[str, ...] = ()
    error: str | None = None


class DependencyAuditor:
    """Audits ELARA's declared Python runtime and package requirements."""

    _IMPORT_NAMES = {"google-genai": "google.genai"}

    def __init__(
        self,
        requirements: dict[str, str] | None = None,
        *,
        version_lookup=version,
        import_checker=importlib.import_module,
    ):
        self._include_runtime = requirements is None
        self.requirements = (
            self.project_requirements()
            if requirements is None
            else {
                name: (specifier, "")
                for name, specifier in requirements.items()
            }
        )
        self._version_lookup = version_lookup
        self._import_checker = import_checker

    @staticmethod
    def _find_project_root() -> Path:
        """Walk up from this file's directory looking for pyproject.toml.

        More robust than a fixed ``parents[N]`` assumption: works regardless
        of how deep this module sits under the project root, and still
        resolves correctly for editable installs where ``__file__`` points
        at the source tree.
        """
        current = Path(__file__).resolve().parent
        for parent in [current] + list(current.parents):
            if (parent / "pyproject.toml").is_file():
                return parent
        raise FileNotFoundError(
            "Could not find pyproject.toml walking up from "
            f"{Path(__file__).resolve()}"
        )

    @staticmethod
    def project_requirements() -> dict[str, str]:
        project_root = DependencyAuditor._find_project_root()
        project_file = project_root / "pyproject.toml"
        data = tomllib.loads(project_file.read_text(encoding="utf-8"))
        requirements = {}

        for requirement in data["project"].get("dependencies", []):
            name, extras, specifier = DependencyAuditor._split_requirement(requirement)
            requirements[name] = (specifier or "required", extras)

        return requirements

    @staticmethod
    def _split_requirement(requirement: str) -> tuple[str, str, str]:
        """Split a PEP 508 requirement into (name, extras, specifier).

        ``name`` has no extras bracket. ``extras`` is the bracketed portion
        including brackets (e.g. ``"[standard]"``) or empty. ``specifier``
        is the version specifier only — any environment marker after ``;`` is
        stripped and not included.
        """
        requirement = requirement.strip()
        if not requirement:
            return "", "", ""

        # 1. Find where the name ends: first occurrence of [, <, >, =, !, ~, ;
        name_end = len(requirement)
        for index, char in enumerate(requirement):
            if char in "<>=!~;[":
                name_end = index
                break

        name = requirement[:name_end].strip()
        rest = requirement[name_end:]

        # 2. Extract extras if present
        extras = ""
        if rest.startswith("["):
            bracket_end = rest.find("]")
            if bracket_end != -1:
                extras = rest[: bracket_end + 1]
                rest = rest[bracket_end + 1 :]
            else:
                # Malformed: [ without closing ] — treat whole string as name.
                return requirement, "", ""

        # 3. Separate version specifier from environment marker.
        #    Everything after the first ; is an environment marker and is
        #    discarded for version-compatibility purposes.
        if ";" in rest:
            version_part, _marker = rest.split(";", 1)
        else:
            version_part = rest

        version_part = version_part.strip()

        # 4. Find version specifier start within the version-only portion.
        specifier_start = len(version_part)
        for index, char in enumerate(version_part):
            if char in "<>=!~":
                specifier_start = index
                break

        specifier = version_part[specifier_start:].strip()
        return name, extras, specifier

    def audit(self) -> list[DependencyStatus]:
        results = []
        if self._include_runtime:
            results.append(self._runtime_status())

        for name, (specifier, extras) in self.requirements.items():
            results.append(self._package_status(name, specifier, extras))

        return results

    def _runtime_status(self) -> DependencyStatus:
        required = ">=3.14,<3.15"
        installed = ".".join(map(str, sys.version_info[:3]))
        compatible = Version(installed) in SpecifierSet(required)
        return DependencyStatus(
            name="python",
            required=required,
            installed=installed,
            available=compatible,
            compatible=compatible,
            error=None if compatible else "Unsupported Python runtime",
            provisionable=False,
        )

    def _package_status(self, name: str, specifier: str, extras: str = "") -> DependencyStatus:
        try:
            installed = self._version_lookup(name)
        except PackageNotFoundError:
            return DependencyStatus(name, specifier, None, False, False, extras=extras)

        compatible = self._version_is_compatible(installed, specifier)
        if not compatible:
            return DependencyStatus(
                name, specifier, installed, True, False,
                "Installed version is incompatible",
                extras=extras,
            )

        try:
            self._import_checker(self._IMPORT_NAMES.get(name, name))
        except (ImportError, AttributeError, TypeError) as exc:
            return DependencyStatus(
                name, specifier, installed, True, False,
                f"Import verification failed: {type(exc).__name__}",
                extras=extras,
            )

        return DependencyStatus(name, specifier, installed, True, True, extras=extras)

    @staticmethod
    def _version_is_compatible(installed: str, required: str) -> bool:
        if not required or required == "required":
            return True
        try:
            return Version(installed) in SpecifierSet(required)
        except (InvalidSpecifier, InvalidVersion):
            return False

    def all_available(self) -> bool:
        return all(
            item.available and item.compatible
            for item in self.audit()
        )


class DependencyProvisioner:
    """Repairs failed declared Python dependencies and verifies each repair."""

    def __init__(
        self,
        auditor: DependencyAuditor,
        *,
        runner=subprocess.run,
    ):
        self.auditor = auditor
        self._runner = runner

    def provision(self) -> ProvisionResult:
        initial = self.auditor.audit()
        failed = [
            status for status in initial
            if not (status.available and status.compatible)
        ]

        non_provisionable = [
            status for status in failed if not status.provisionable
        ]
        if non_provisionable:
            return ProvisionResult(
                False,
                tuple(initial),
                error="Python runtime does not meet ELARA requirements",
            )

        attempted = []
        for status in failed:
            attempted.append(status.name)
            try:
                result = self._runner(
                    [
                        sys.executable,
                        "-m",
                        "pip",
                        "install",
                        "--disable-pip-version-check",
                        "--upgrade",
                        self._install_target(status),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
            except (OSError, subprocess.TimeoutExpired):
                return ProvisionResult(
                    False,
                    tuple(self.auditor.audit()),
                    tuple(attempted),
                    f"Failed to provision dependency: {status.name}",
                )

            if result.returncode != 0:
                return ProvisionResult(
                    False,
                    tuple(self.auditor.audit()),
                    tuple(attempted),
                    f"Failed to provision dependency: {status.name}",
                )

        statuses = tuple(self.auditor.audit())
        success = all(
            status.available and status.compatible
            for status in statuses
        )
        return ProvisionResult(
            success,
            statuses,
            tuple(attempted),
            None if success else "Dependency verification failed",
        )

    @staticmethod
    def _install_target(status: DependencyStatus) -> str:
        specifier = status.required
        if not specifier or specifier == "required":
            return f"{status.name}{status.extras}"
        return f"{status.name}{status.extras}{specifier}"
