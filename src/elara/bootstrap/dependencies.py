from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version


@dataclass(frozen=True)
class DependencyStatus:
    name: str
    required: str
    installed: str | None
    available: bool
    compatible: bool


class DependencyAuditor:
    def __init__(self, requirements: dict[str, str] | None = None):
        self.requirements = requirements or {}

    def audit(self) -> list[DependencyStatus]:
        results = []

        for name, required in self.requirements.items():
            try:
                installed = version(name)
                available = True
            except PackageNotFoundError:
                installed = None
                available = False

            results.append(
                DependencyStatus(
                    name=name,
                    required=required,
                    installed=installed,
                    available=available,
                    compatible=available,
                )
            )

        return results

    def all_available(self) -> bool:
        return all(item.available for item in self.audit())
