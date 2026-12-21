"""Conservative changed-file test selection for ELARA CI.

Unknown source/configuration changes deliberately fall back to the full suite.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import PurePosixPath
from typing import Iterable

WHATSAPP_TESTS = [
    "tests/test_whatsapp_account_runtime.py",
    "tests/test_whatsapp_recovery.py",
    "tests/test_whatsapp_live_readiness.py",
    "tests/test_whatsapp_voice_worker.py",
    "tests/test_whatsapp_channel.py",
    "tests/test_whatsapp_worker_manager.py",
    "tests/api/test_whatsapp_account_routes.py",
    "tests/test_whatsapp_webhook_owner_isolation.py",
]
CORE_TESTS = [
    "tests/test_memory.py",
    "tests/test_provider_router.py",
    "tests/test_provider_factory.py",
    "tests/test_sessions.py",
    "tests/test_account_provider_config.py",
    "tests/test_provider_outbound_http.py",
    "tests/test_freellm_provider.py",
    "tests/test_freellm_streaming.py",
    "tests/test_ollama_provider.py",
    "tests/test_magnitude_provider.py",
    "tests/test_cli_lifecycle.py",
]
SECURITY_TESTS = [
    "tests/api",
    "tests/security",
    "tests/tasks",
    "tests/test_security_engine.py",
    "tests/test_tool_executor.py",
    "tests/test_safety_policy.py",
]
API_TESTS = ["tests/api", "tests/chat", "tests/tasks"]
CHAT_TESTS = [
    "tests/chat",
    "tests/security/test_account_backup.py",
    "tests/api/test_account_backup_routes.py",
    "tests/test_chat_persistence_e2e.py",
    "tests/test_ci_test_selector.py",
]

DOC_PREFIXES = ("docs/",)
DOC_FILES = {"README.md", "CHANGELOG.md", "CONTRIBUTING.md"}


def select_tests(paths: Iterable[str]) -> dict[str, object]:
    changed = sorted({str(PurePosixPath(p)) for p in paths if p})
    if not changed:
        return {"mode": "full", "tests": [], "reason": "no changed paths; fail-safe"}

    if all(p.startswith(DOC_PREFIXES) or p in DOC_FILES or p.endswith(".md") for p in changed):
        return {"mode": "docs", "tests": [], "reason": "documentation-only change"}

    selected: set[str] = set()
    full = False
    for path in changed:
        if path in {"src/elara/ci_test_selector.py", ".github/workflows/smart-ci.yml"}:
            selected.add("tests/test_ci_test_selector.py")
        elif path.startswith("tests/"):
            if path.endswith(".py") and not any(c in path for c in "*?[]"):
                selected.add(path)
            else:
                full = True
        elif path.startswith("src/elara/channels/whatsapp/"):
            selected.update(WHATSAPP_TESTS)
        elif path.startswith("src/elara/chat/"):
            selected.update(CHAT_TESTS)
        elif path == "src/elara/data_migration.py":
            selected.add("tests/security/test_data_migration.py")
        elif path in {"ui/index.html", "ui/scripts/auth.js", "ui/scripts/main.js", "ui/scripts/api.js"}:
            selected.add("tests/api/test_google_auth_routes.py")
            selected.add("tests/ui/test_first_run_browser.py")
        elif path == "src/elara/api/central_provider_routes.py":
            selected.add("tests/api/test_central_provider_routes.py")
        elif path == "src/elara/api/server.py":
            selected.add("tests/test_central_provider_chat_e2e.py")
        elif path.startswith(("src/elara/api/", "src/elara/security/", "src/elara/tasks/")):
            selected.update(API_TESTS)
            selected.update(SECURITY_TESTS)
        elif path.startswith(("src/elara/memory/", "src/elara/providers/", "src/elara/brain/", "src/elara/tools/", "src/elara/sessions/", "src/elara/agents/", "src/elara/skills/", "src/elara/execution/")):
            selected.update(CORE_TESTS)
        elif path in {"install.sh", "install.ps1"} or path.startswith(("scripts/", ".github/workflows/")):
            # Installer/workflow coverage is supplied by dedicated workflows.
            continue
        elif path.startswith(("docs/",)) or path.endswith(".md"):
            continue
        else:
            full = True

    if full:
        return {"mode": "full", "tests": [], "reason": "unmapped source/configuration change"}
    if not selected:
        return {"mode": "targeted", "tests": [], "reason": "dedicated workflow owns these changes"}
    return {"mode": "targeted", "tests": sorted(selected), "reason": "mapped changed files to regression suites"}


def changed_paths(base: str, head: str) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{head}"],
        check=True, capture_output=True, text=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()
    try:
        paths = changed_paths(args.base, args.head)
    except (subprocess.CalledProcessError, OSError):
        plan = {"mode": "full", "tests": [], "reason": "unable to calculate diff; fail-safe"}
    else:
        plan = select_tests(paths)
    print(json.dumps(plan, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
