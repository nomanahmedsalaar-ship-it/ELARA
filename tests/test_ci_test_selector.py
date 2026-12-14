from elara.ci_test_selector import select_tests


def test_docs_only_skips_pytest():
    plan = select_tests(["README.md", "docs/setup.md"])
    assert plan["mode"] == "docs"
    assert plan["tests"] == []


def test_whatsapp_change_selects_isolation_regressions():
    plan = select_tests(["src/elara/channels/whatsapp/worker.py"])
    assert plan["mode"] == "targeted"
    assert "tests/test_whatsapp_account_runtime.py" in plan["tests"]
    assert "tests/test_whatsapp_webhook_owner_isolation.py" in plan["tests"]


def test_auth_change_selects_api_and_security_suites():
    plan = select_tests(["src/elara/api/auth_routes.py"])
    assert plan["mode"] == "targeted"
    assert "tests/api" in plan["tests"]
    assert "tests/security" in plan["tests"]


def test_unknown_source_change_falls_back_to_full_suite():
    plan = select_tests(["src/elara/unmapped_new_area.py"])
    assert plan["mode"] == "full"


def test_test_file_change_runs_that_test_file():
    plan = select_tests(["tests/test_sessions.py"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/test_sessions.py"]


def test_installer_change_is_delegated_to_installer_workflow():
    plan = select_tests(["install.ps1"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == []
