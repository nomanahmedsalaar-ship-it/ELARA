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


def test_selector_implementation_change_runs_its_own_tests():
    plan = select_tests(["src/elara/ci_test_selector.py"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/test_ci_test_selector.py"]


def test_smart_ci_workflow_change_runs_selector_tests():
    plan = select_tests([".github/workflows/smart-ci.yml"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/test_ci_test_selector.py"]



def test_data_migration_change_selects_its_security_regressions():
    plan = select_tests(["src/elara/data_migration.py"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/security/test_data_migration.py"]

 
def test_auth_ui_change_selects_google_auth_regression_only():
    plan = select_tests(["ui/scripts/auth.js"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/api/test_google_auth_routes.py", "tests/ui/test_first_run_browser.py"]


def test_central_provider_route_change_selects_focused_regression():
    plan = select_tests(["src/elara/api/central_provider_routes.py"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/api/test_central_provider_routes.py"]



def test_chat_server_change_selects_readiness_e2e_regressions():
    plan = select_tests(["src/elara/api/server.py"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/test_central_provider_chat_e2e.py"]



def test_browser_api_client_change_selects_auth_setup_regressions():
    plan = select_tests(["ui/scripts/api.js"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/api/test_google_auth_routes.py", "tests/ui/test_first_run_browser.py"]


def test_first_run_html_change_selects_google_auth_regression():
    plan = select_tests(["ui/index.html"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/api/test_google_auth_routes.py", "tests/ui/test_first_run_browser.py"]


def test_main_ui_change_selects_google_auth_regressions():
    plan = select_tests(["ui/scripts/main.js"])
    assert plan["mode"] == "targeted"
    assert plan["tests"] == ["tests/api/test_google_auth_routes.py", "tests/ui/test_first_run_browser.py"]



def test_chat_repository_change_selects_owner_scoped_backup_regressions():
    plan = select_tests(["src/elara/chat/repository.py"])
    assert plan["mode"] == "targeted"
    assert "tests/chat" in plan["tests"]
    assert "tests/security/test_account_backup.py" in plan["tests"]
    assert "tests/api/test_account_backup_routes.py" in plan["tests"]
    assert "tests/test_chat_persistence_e2e.py" in plan["tests"]
