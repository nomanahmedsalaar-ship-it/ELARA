from elara.bootstrap import DependencyAuditor, DependencyStatus


def test_dependency_auditor_detects_installed_package():
    auditor = DependencyAuditor(
        {"pytest": "required"}
    )

    results = auditor.audit()

    assert len(results) == 1
    assert isinstance(results[0], DependencyStatus)
    assert results[0].name == "pytest"
    assert results[0].available is True
    assert results[0].installed


def test_dependency_auditor_detects_missing_package():
    auditor = DependencyAuditor(
        {"package_that_does_not_exist_elara": "required"}
    )

    results = auditor.audit()

    assert len(results) == 1
    assert results[0].available is False
    assert results[0].installed is None
    assert auditor.all_available() is False
