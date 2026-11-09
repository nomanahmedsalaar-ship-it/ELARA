from types import SimpleNamespace

from elara.bootstrap import (
    DependencyAuditor,
    DependencyProvisioner,
    DependencyStatus,
)


def test_dependency_auditor_detects_installed_package():
    auditor = DependencyAuditor({"pytest": "required"})

    results = auditor.audit()

    assert len(results) == 1
    assert isinstance(results[0], DependencyStatus)
    assert results[0].name == "pytest"
    assert results[0].available is True
    assert results[0].compatible is True
    assert results[0].installed


def test_dependency_auditor_detects_missing_package():
    auditor = DependencyAuditor({"package_that_does_not_exist_elara": "required"})

    results = auditor.audit()

    assert len(results) == 1
    assert results[0].available is False
    assert results[0].installed is None
    assert auditor.all_available() is False


def test_dependency_auditor_detects_broken_import():
    auditor = DependencyAuditor(
        {"pytest": "required"},
        import_checker=lambda name: (_ for _ in ()).throw(ImportError(name)),
    )

    status = auditor.audit()[0]

    assert status.available is True
    assert status.compatible is False
    assert status.error == "Import verification failed: ImportError"


class MutableAuditor:
    def __init__(self, statuses):
        self.statuses = statuses

    def audit(self):
        return list(self.statuses)


def test_dependency_provisioner_repairs_and_verifies_dependency():
    missing = DependencyStatus("example", ">=1", None, False, False)
    repaired = DependencyStatus("example", ">=1", "1.0", True, True)
    auditor = MutableAuditor([missing])

    def runner(*args, **kwargs):
        auditor.statuses = [repaired]
        return SimpleNamespace(returncode=0)

    result = DependencyProvisioner(auditor, runner=runner).provision()

    assert result.success is True
    assert result.attempted == ("example",)
    assert result.statuses == (repaired,)


def test_dependency_provisioner_reports_install_failure():
    missing = DependencyStatus("example", "required", None, False, False)
    auditor = MutableAuditor([missing])

    result = DependencyProvisioner(
        auditor,
        runner=lambda *args, **kwargs: SimpleNamespace(returncode=1),
    ).provision()

    assert result.success is False
    assert result.error == "Failed to provision dependency: example"


def test_dependency_provisioner_rejects_failed_post_install_verification():
    missing = DependencyStatus("example", "required", None, False, False)
    auditor = MutableAuditor([missing])

    result = DependencyProvisioner(
        auditor,
        runner=lambda *args, **kwargs: SimpleNamespace(returncode=0),
    ).provision()

    assert result.success is False
    assert result.error == "Dependency verification failed"


# --- New: _split_requirement tests ---


def test_split_requirement_with_extras_and_version():
    name, extras, specifier = DependencyAuditor._split_requirement(
        "uvicorn[standard]>=0.35,<1"
    )
    assert name == "uvicorn"
    assert extras == "[standard]"
    assert specifier == ">=0.35,<1"


def test_split_requirement_with_multiple_extras():
    name, extras, specifier = DependencyAuditor._split_requirement(
        "package[extra1,extra2]==1.2.3"
    )
    assert name == "package"
    assert extras == "[extra1,extra2]"
    assert specifier == "==1.2.3"


def test_split_requirement_plain_version():
    name, extras, specifier = DependencyAuditor._split_requirement("fastapi>=0.100")
    assert name == "fastapi"
    assert extras == ""
    assert specifier == ">=0.100"


def test_split_requirement_no_specifier():
    name, extras, specifier = DependencyAuditor._split_requirement("pytest")
    assert name == "pytest"
    assert extras == ""
    assert specifier == ""


def test_split_requirement_with_environment_marker():
    name, extras, specifier = DependencyAuditor._split_requirement(
        "somepkg>=1; python_version < '3.14'"
    )
    assert name == "somepkg"
    assert extras == ""
    assert specifier == ">=1"


def test_split_requirement_empty_string():
    name, extras, specifier = DependencyAuditor._split_requirement("")
    assert name == ""
    assert extras == ""
    assert specifier == ""


def test_split_requirement_whitespace_only():
    name, extras, specifier = DependencyAuditor._split_requirement("   ")
    assert name == ""
    assert extras == ""
    assert specifier == ""


# --- New: _version_is_compatible tests ---


def test_version_is_compatible_true():
    assert DependencyAuditor._version_is_compatible("0.53.0", ">=0.35,<1") is True


def test_version_is_compatible_false():
    assert DependencyAuditor._version_is_compatible("0.30.0", ">=0.35,<1") is False


def test_version_is_compatible_required_any():
    assert DependencyAuditor._version_is_compatible("1.0", "required") is True


def test_version_is_compatible_empty_specifier():
    assert DependencyAuditor._version_is_compatible("1.0", "") is True


def test_version_is_compatible_invalid_specifier_returns_false():
    assert DependencyAuditor._version_is_compatible("1.0", "not-a-spec") is False


# --- New: project_requirements / auto-discovery tests ---


def test_project_requirements_returns_uvicorn_with_extras():
    requirements = DependencyAuditor.project_requirements()
    assert "uvicorn" in requirements
    specifier, extras = requirements["uvicorn"]
    assert specifier == ">=0.35,<1"
    assert extras == "[standard]"


def test_project_requirements_returns_all_declared_deps():
    requirements = DependencyAuditor.project_requirements()
    names = set(requirements.keys())
    # rich added for CLI formatting support
    # python-jose added for JWT auth (B3 Voice/WS auth)
    assert names == {"fastapi", "pydantic", "google-genai", "uvicorn", "rich", "python-jose"}


def test_project_requirements_extras_preserved_for_install():
    requirements = DependencyAuditor.project_requirements()
    _, extras = requirements["uvicorn"]
    assert extras == "[standard]"
    # The install target should reconstruct the full requirement with extras.
    status = DependencyStatus(
        name="uvicorn",
        required=requirements["uvicorn"][0],
        installed="0.53.0",
        available=True,
        compatible=True,
        extras=extras,
    )
    target = DependencyProvisioner._install_target(status)
    assert target == "uvicorn[standard]>=0.35,<1"


# --- New: install target tests ---


def test_install_target_preserves_extras():
    status = DependencyStatus(
        name="uvicorn",
        required=">=0.35,<1",
        installed="0.53.0",
        available=True,
        compatible=True,
        extras="[standard]",
    )
    assert DependencyProvisioner._install_target(status) == "uvicorn[standard]>=0.35,<1"


def test_install_target_no_extras_no_specifier():
    status = DependencyStatus(
        name="pytest",
        required="required",
        installed="1.0.0",
        available=True,
        compatible=True,
        extras="",
    )
    assert DependencyProvisioner._install_target(status) == "pytest"


def test_install_target_no_extras_with_specifier():
    status = DependencyStatus(
        name="fastapi",
        required=">=0.141,<1",
        installed="0.141.1",
        available=True,
        compatible=True,
        extras="",
    )
    assert DependencyProvisioner._install_target(status) == "fastapi>=0.141,<1"


def test_install_target_with_extras_no_specifier():
    status = DependencyStatus(
        name="somepkg",
        required="required",
        installed="1.0",
        available=True,
        compatible=True,
        extras="[extra]",
    )
    assert DependencyProvisioner._install_target(status) == "somepkg[extra]"


# --- New: environment marker regression tests ---


def test_split_requirement_extras_and_environment_marker():
    name, extras, specifier = DependencyAuditor._split_requirement(
        "somepkg[extra]; python_version >= '3.14'"
    )
    assert name == "somepkg"
    assert extras == "[extra]"
    assert specifier == ""


def test_split_requirement_version_and_environment_marker():
    name, extras, specifier = DependencyAuditor._split_requirement(
        "somepkg>=1,<2; sys_platform == 'win32'"
    )
    assert name == "somepkg"
    assert extras == ""
    assert specifier == ">=1,<2"


def test_split_requirement_only_environment_marker():
    name, extras, specifier = DependencyAuditor._split_requirement(
        "somepkg; python_version < '3.14'"
    )
    assert name == "somepkg"
    assert extras == ""
    assert specifier == ""


def test_split_requirement_multipart_version_and_marker():
    name, extras, specifier = DependencyAuditor._split_requirement(
        "uvicorn[standard]>=0.35,<1; python_version >= '3.14'"
    )
    assert name == "uvicorn"
    assert extras == "[standard]"
    assert specifier == ">=0.35,<1"


# --- New: robust project-root discovery tests ---


def test_find_project_root_returns_directory_with_pyproject():
    root = DependencyAuditor._find_project_root()
    assert root.is_dir()
    assert (root / "pyproject.toml").is_file()


def test_find_project_root_finds_elara_root():
    root = DependencyAuditor._find_project_root()
    assert root.name.lower() == "elara"
    assert (root / "pyproject.toml").is_file()
    assert (root / "src").is_dir()
    assert (root / "tests").is_dir()


def test_project_requirements_reads_from_discovered_root():
    requirements = DependencyAuditor.project_requirements()
    # uvicorn is declared in the repo's pyproject.toml with extras.
    assert "uvicorn" in requirements
    specifier, extras = requirements["uvicorn"]
    assert specifier == ">=0.35,<1"
    assert extras == "[standard]"
