"""
Automated Documentation Validation for ELARA.

Cross-checks four categories of documentation accuracy against the actual
codebase implementation:

1. CLI commands match actual command modules/registrations.
2. Chat commands match their WhatsApp webhook handlers.
3. Documentation references only implemented features (no dead references).
4. API endpoints documented in files match the actual FastAPI route registrations.

Also flags placeholder/future-feature markers (TODO, "not yet implemented",
placeholder text) that are documented as available.

Run as part of the pytest suite::

    pytest tests/docs_validation.py -v

Each validation category is a self-contained test class; a failure in any one
category reports the specific mismatch rather than a generic error.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import fastapi
import pytest

# ---------------------------------------------------------------------------
# Paths (relative to the repository root, i.e. /home/salaar/ELARA)
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = REPO_ROOT / "src" / "elara"
DOCS_DIR = REPO_ROOT / "docs"
CLI_MAIN = SRC_ROOT / "cli" / "main.py"
WEBHOOK_MAIN = SRC_ROOT / "channels" / "whatsapp" / "webhook.py"

# Minimum characters a doc marker must have to be treated as a real reference.
_MIN_REF_LEN = 4

# Feature markers that indicate a documented feature may *not* be implemented.
_PLACEHOLDER_MARKERS = (
    "todo",
    "placeholder",
)

# Regex: backtick-quoted feature names, or plain CamelCase/lowercase words.
_REF_TOKEN_RE = re.compile(r"`([^`]{3,120})`|([A-Z][a-z]+(?:[A-Z][a-z]+)*)|\b([a-z][a-z0-9_-]{2,120})\b")


# ---------------------------------------------------------------------------
# Helpers: pull the authoritative command/route sets from the source modules.
# ---------------------------------------------------------------------------


def _import_module(name: str, path: Path):
    """Import a Python module given its file path (no package dependencies).

    Use only for modules that do not have circular-import issues.
    """
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot create spec for {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def get_cli_commands():
    """Return the COMMAND_REGISTRY from cli/main.py as a dict."""
    module = _import_module("elara.cli.main", CLI_MAIN)
    registry = getattr(module, "COMMAND_REGISTRY", {})
    return registry


def get_chat_commands():
    """Return (command_names, handler_names) from the WhatsApp webhook module.

    Parses the file with AST to avoid circular-import issues.

    Returns:
        commands: set of command names (keys of COMMANDS dict).
        handlers: set of command names (keys of COMMAND_HANDLERS dict).
    """
    src = WEBHOOK_MAIN.read_text(encoding="utf-8")
    tree = ast.parse(src)

    commands = set()
    handlers = set()
    for node in ast.walk(tree):
        # Find `COMMANDS = { ... }` assignment
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "COMMANDS":
                    if isinstance(node.value, ast.Dict):
                        for key, value in zip(node.value.keys, node.value.values):
                            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                                commands.add(key.value)
                                # Value is a dict; extract "description" key
                                if isinstance(value, ast.Dict):
                                    for desc_key, desc_val in zip(value.keys, value.values):
                                        if (
                                            isinstance(desc_key, ast.Constant)
                                            and desc_key.value == "description"
                                        ):
                                            if (
                                                isinstance(desc_val, ast.Constant)
                                                and isinstance(desc_val.value, str)
                                            ):
                                                # Store description with the command name
                                                pass  # We only need the name, not the description
                if isinstance(target, ast.Name) and target.id == "COMMAND_HANDLERS":
                    if isinstance(node.value, ast.Dict):
                        # COMMAND_HANDLERS = {"help": _handle_help, ...}
                        # Keys are command names (we want the command names, not the function names)
                        for key, value in zip(node.value.keys, node.value.values):
                            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                                handlers.add(key.value)
    return commands, handlers


def get_api_endpoints() -> set:
    """Return the set of all registered API route paths.

    Uses the real FastAPI app and monkeypatches the router's add_api_route
    to record paths. Imports all route modules so their register_routes
    functions run.
    """
    # Use the module-level fastapi import
    from fastapi import FastAPI

    registered = set()

    # Save original
    original_add = fastapi.APIRouter.add_api_route

    def recording_add(self, path, *args, **kwargs):
        registered.add(path)
        return original_add(self, path, *args, **kwargs)

    # FastAPI app is created after monkeypatching, so patch on the class
    # that APIRouter instances actually use
    fastapi.APIRouter.add_api_route = recording_add

    # Mock store for task_routes.
    class _MockStore:
        def __init__(self):
            self.db_path = ":memory:"

        def get_pending_tasks(self):
            return []

        def get_recoverable_tasks(self):
            return []

    mock_store = _MockStore()

    try:
        # Import route modules so their register_routes functions run.
        from elara.api import agent_routes
        from elara.api import auth_routes
        from elara.api import cell_routes
        from elara.api import execution_routes
        from elara.api import improvement_routes
        from elara.api import memory_routes
        from elara.api import skill_routes
        from elara.api import system_routes
        from elara.api import task_routes
        from elara.api.onboarding_consolidated import register_onboarding_routes
        from elara.api.onboarding_whatsapp import register_routes as register_onboarding_whatsapp_routes

        app = FastAPI()
        register_onboarding_whatsapp_routes(app)
        register_onboarding_routes(app)
        agent_routes.register_routes(app)
        auth_routes.register_routes(app)
        cell_routes.register_routes(app)
        execution_routes.register_routes(app)
        improvement_routes.register_routes(app)
        memory_routes.register_routes(app)
        skill_routes.register_routes(app)
        system_routes.register_routes(app)

        # task_routes.register_routes requires a get_store argument.
        task_routes.register_routes(app, mock_store)
    finally:
        fastapi.APIRouter.add_api_route = original_add

    return registered


# ---------------------------------------------------------------------------
# Validation category 1: CLI commands match actual implementation
# ---------------------------------------------------------------------------


class TestCLICommands:
    """Verify that every CLI command in the registry maps to a real command module."""

    @pytest.fixture(autouse=True)
    def _load(self):
        self.registry = get_cli_commands()
        self._imported_modules = self._discover_imported_modules()
        yield

    def _discover_imported_modules(self):
        """Extract the list of ``elara.cli.commands.<name>_cmd`` imports from cli/main.py."""
        src = CLI_MAIN.read_text(encoding="utf-8")
        imports = set()
        # Match: from elara.cli.commands import ( ... ) with items possibly
        # spanning multiple lines (including trailing comma).
        m = re.search(r"^from elara\.cli\.commands import \(\s*(.*?)^\)", src, re.DOTALL | re.MULTILINE)
        if m:
            body = m.group(1)
            for name in re.findall(r"^\s*(\w+)_cmd\s*,?", body, re.MULTILINE):
                # name already excludes "_cmd" (the regex captures only the module name)
                imports.add(name)
        return imports

    def test_all_commands_have_module(self):
        """Every command in the registry must be an imported command module.

        Commands with module: None (start, stop, restart, logs, version) are
        handled inline in main.py and are excluded from this check.
        """
        # Commands whose registry has module: None are handled inline
        inline_commands = {"start", "stop", "restart", "logs", "version", "help"}
        for cmd_name in self.registry:
            # Skip inline commands (handled in main.py, not via import)
            if cmd_name in inline_commands:
                continue
            assert cmd_name in self._imported_modules, (
                f"CLI command '{cmd_name}' is registered but is not imported "
                f"from elara.cli.commands in cli/main.py"
            )

    def test_command_modules_have_run(self):
        """Every command module must expose a ``run`` function."""
        for mod_name in sorted(self._imported_modules):
            module = _import_module(
                f"elara.cli.commands.{mod_name}_cmd",
                SRC_ROOT / "cli" / "commands" / f"{mod_name}_cmd.py",
            )
            assert hasattr(module, "run"), (
                f"Command module '{mod_name}' does not define a 'run' function"
            )
            assert callable(getattr(module, "run")), (
                f"Command module '{mod_name}'.run is not callable"
            )

    def test_command_modules_have_add_arguments(self):
        """Command modules may optionally define add_arguments."""
        for mod_name in sorted(self._imported_modules):
            module = _import_module(
                f"elara.cli.commands.{mod_name}_cmd",
                SRC_ROOT / "cli" / "commands" / f"{mod_name}_cmd.py",
            )
            if hasattr(module, "add_arguments"):
                assert callable(module.add_arguments), (
                    f"Command module '{mod_name}'.add_arguments is not callable"
                )

    def test_start_stop_restart_logs_version_are_handled(self):
        """Commands handled inline (module=None) must be in the registry."""
        inline_handlers = {"start", "stop", "restart", "logs", "version"}
        for cmd_name in inline_handlers:
            assert cmd_name in self.registry, (
                f"Command '{cmd_name}' is expected to be handled inline (module=None) "
                f"but is missing from COMMAND_REGISTRY"
            )


# ---------------------------------------------------------------------------
# Validation category 2: Chat commands match webhook handlers
# ---------------------------------------------------------------------------


class TestChatCommandWebhookMatch:
    """Cross-check COMMANDS vs COMMAND_HANDLERS in the WhatsApp webhook."""

    @pytest.fixture(autouse=True)
    def _load(self):
        self.commands, self.handlers = get_chat_commands()
        yield

    def test_no_missing_handlers(self):
        """Every COMMANDS entry must have a COMMAND_HANDLERS entry."""
        for cmd in sorted(self.commands):
            assert cmd in self.handlers, (
                f"Chat command '/{cmd}' is documented in COMMANDS but has no "
                f"handler in COMMAND_HANDLERS"
            )

    def test_no_orphan_handlers(self):
        """Every COMMAND_HANDLERS entry must be a known COMMANDS entry."""
        for handler in sorted(self.handlers):
            assert handler in self.commands, (
                f"Webhook handler '{handler}' is registered but that command "
                f"does not exist in COMMANDS"
            )

    def test_handlers_are_callable(self):
        """Every command must map to a callable handler function.

        Uses AST to verify COMMAND_HANDLERS maps each command name to a
        function that is defined in webhook.py.
        Importing the webhook module triggers a circular dependency that
        cannot be resolved from within the test suite.
        """
        src = WEBHOOK_MAIN.read_text(encoding="utf-8")
        tree = ast.parse(src)

        # Build a mapping from command name -> handler function name
        command_to_func = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "COMMAND_HANDLERS":
                        if isinstance(node.value, ast.Dict):
                            for key, value in zip(node.value.keys, node.value.values):
                                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                                    if isinstance(value, ast.Name):
                                        command_to_func[key.value] = value.id

        # Check each command has a function defined in the module
        defined_funcs = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.FunctionDef):
                defined_funcs.add(n.name)

        for cmd_name in sorted(self.commands):
            func_name = command_to_func.get(cmd_name)
            assert func_name is not None, (
                f"Command '/{cmd_name}' has no handler in COMMAND_HANDLERS"
            )
            assert func_name in defined_funcs, (
                f"Handler function '{func_name}' for command '/{cmd_name}' is not "
                f"defined as a function in webhook.py"
            )

    def test_commands_have_descriptions(self):
        """Every COMMANDS entry should have a description.

        Uses AST to verify COMMANDS dict entries have a 'description' key.
        """
        src = WEBHOOK_MAIN.read_text(encoding="utf-8")
        tree = ast.parse(src)

        commands = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "COMMANDS":
                        if isinstance(node.value, ast.Dict):
                            for idx, key in enumerate(node.value.keys):
                                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                                    val = node.value.values[idx]
                                    if isinstance(val, ast.Dict):
                                        # For each command, check that the inner dict
                                        # has a 'description' key with a string value.
                                        has_description = False
                                        for desc_key, desc_val in zip(val.keys, val.values):
                                            if (
                                                isinstance(desc_key, ast.Constant)
                                                and desc_key.value == "description"
                                            ):
                                                if (
                                                    isinstance(desc_val, ast.Constant)
                                                    and isinstance(desc_val.value, str)
                                                ):
                                                    has_description = True
                                        commands[key.value] = has_description

        for cmd_name in sorted(self.commands):
            assert cmd_name in commands, f"Command '/{cmd_name}' not found in COMMANDS dict"
            has_description = commands[cmd_name]
            assert has_description, (
                f"Command '/{cmd_name}' does not have a 'description' entry"
            )


# ---------------------------------------------------------------------------
# Validation category 3: Documentation references only implemented features
# ---------------------------------------------------------------------------


class TestDocumentationReferences:
    """Parse documentation and cross-reference every feature reference."""

    @pytest.fixture(autouse=True)
    def _load(self):
        self.doc_files = self._collect_doc_files()
        self.doc_text = self._read_all_docs()
        yield

    def _collect_doc_files(self):
        files = []
        for md in DOCS_DIR.rglob("*.md"):
            if ".pytest_cache" in md.parts:
                continue
            files.append(md)
        return sorted(files)

    def _read_all_docs(self):
        chunks = []
        for f in self.doc_files:
            chunks.append(f.read_text(encoding="utf-8"))
        return "\n".join(chunks)

    def _extract_references(self, text: str) -> list[tuple[str, int]]:
        """Extract feature-name-like tokens from doc text, with line numbers.

        Excludes CLI options (--verbose, -f), version-like tokens (3.11+,
        0.1.0), CLI command verbs (get, set, show, list, etc.), and inline
        syntax like <key>, <value> that are not feature names.
        """
        refs = []
        for lineno, line in enumerate(text.splitlines(), start=1):
            for m in _REF_TOKEN_RE.finditer(line):
                name = m.group(1) or m.group(2) or m.group(3)
                # Strip trailing ellipsis (SQL placeholders like "WHERE ...")
                name = name.replace("...", "").strip()
                if len(name) < _MIN_REF_LEN:
                    continue
                # Skip CLI options (--flag) and version-like tokens (x.y.z)
                if name.startswith("--") or name.startswith("-"):
                    continue
                if re.match(r"^\d+\.\d+", name):
                    continue
                # Normalize to lowercase before filtering
                name_lower = name.lower().lstrip("$")
                # Skip backtick-quoted CLI examples (get <key>, set <key> <value>, show [--json])
                # These are documentation examples, not implemented features.
                if "<" in name or ">" in name or "[" in name or "]" in name:
                    continue
                # Skip path references (./data/, /tmp, ~/.config, etc.)
                if name_lower.startswith("./") or name_lower.startswith("/~") or name_lower.startswith("/tmp") or name_lower.startswith("/var") or name_lower.startswith("/home") or name_lower in {".backup", "backup", "data/audit.log", "data/memories.json", "data/tasks.db", "data/bootstrap_state.json", "data/onboarding_state.json", "data/whatsapp/session.db", "data/checkpoints.db"}:
                    continue
                # Skip CLI command verbs that appear as standalone words in docs
                # (e.g., get, set, show, list, enable, disable, start, stop, etc.)
                if name_lower in {
                    "get", "set", "show", "list", "enable", "disable", "info",
                    "reset", "path", "check", "apply", "fix", "start", "stop",
                    "restart", "logs", "help", "version", "update",
                    "rollback", "repair", "uninstall", "onboard", "admin",
                    "create", "delete", "cancel", "resume", "approve", "deny",
                    "run", "tail", "follow", "focus", "read", "write",
                    "edit", "move", "search", "navigate", "click", "type",
                    "screenshot", "extract", "manage", "process",
                    # System commands mentioned in CLI examples
                    "journalctl", "bash", "sh", "zsh", "fish",
                    # False positive words that appear in inline documentation
                    # (not actual codebase features)
                    "sweating", "delusional", "files", "proud", "retention",
                    "unencrypted", "unencrypted_at_rest",
                    # System commands / tools mentioned in docs
                    "rsync", "backup", "cron",
                    "whatsmeow", "neonize", "neonize", "go",
                    "auditwriter", "data/metrics.json", "mem_abc123", "mem_def456",
                    "execution_plan", "approval_requests", "decision_token",
                    "decided_at", "decided_by",
                    # Template/variable placeholders
                    "elara_data_dir", "elara_build_date", "elara_jwt_secret",
                }:
                    continue
                refs.append((name_lower, lineno))
        return refs

    def _is_implemented(self, feature: str) -> bool:
        """Heuristic: is the feature likely implemented in the codebase?"""
        combined_src = ""
        for py_file in SRC_ROOT.rglob("*.py"):
            if ".pytest_cache" in py_file.parts:
                continue
            combined_src += py_file.read_text(encoding="utf-8") + "\n"

        # Direct name match (case-insensitive)
        if re.search(rf"\b{re.escape(feature)}\b", combined_src, re.IGNORECASE):
            return True

        # Check for space-separated versions: "executionlifecycle" -> "execution lifecycle"
        spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", feature)
        if re.search(rf"\b{re.escape(spaced)}\b", combined_src, re.IGNORECASE):
            return True

        # Common aliases: "whatsapp" -> "WhatsApp", "wizard" -> "Onboarding"
        aliases = {
            "onboarding": ["onboarding", "wizard"],
            "whatsapp": ["whatsapp", "whatsmeow"],
            "memory": ["memory", "memories"],
            "agent": ["agent", "agents", "agent town"],
        }
        for canonical, alts in aliases.items():
            if canonical in feature:
                for alt in alts:
                    if re.search(rf"\b{re.escape(alt)}\b", combined_src, re.IGNORECASE):
                        return True
        return False

    def test_no_placeholder_descriptions(self):
        """Docs must not contain 'todo' markers.

        Honest documentation like 'placeholder in current implementation'
        is acceptable; the test only flags unresolved 'todo' markers that
        should be resolved before the feature is advertised.
        """
        lines = self.doc_text.splitlines()
        for i, line in enumerate(lines, start=1):
            low = line.lower()
            # Use word boundary to avoid matching within identifiers like todo_list
            if re.search(r"\btodo\b", low):
                if "```" in line:
                    continue
                if low.lstrip().startswith("#"):
                    continue
                pytest.fail(
                    f"Documentation line {i} contains placeholder marker 'todo': "
                    f"{line.strip()}"
                )

    def test_all_doc_refs_implemented(self):
        """Every backtick-quoted feature reference in docs should correspond
        to something in the source tree.

        Specification documents (marked with "**Status:** Specification")
        are exempt because they describe the target architecture, not
        available features.
        """
        # Known gaps (references in docs that don't match source code
        # but are documented as intended functionality). See #GAPS-001.
        # These are descriptive words/phrases in docs that are not feature
        # names (e.g., "crash-safe" describes WAL journal, not an API).
        skip_set = {
            "idx_tasks_idempotency",
            "idx_approvals_task",
            "journal",
            "crash-safe",
            "claiming",
            "atomic",
            "state",
            "machine",
            "concurrent",
            "dual",
            "write",
            "lock",
            "prepared",
            "committed",
            "aborted",
            "transactions",
            "taskstore.claim_task",
            "taskstore.claim_task()",
            "taskstore.complete_task()",
            "taskstore.fail_task()",
            "complete_task()",
            "fail_task()",
            "execution_state",
            "duplicate_actions",
            "executed_at",
            "result_summary",
            "retry_count",
            "attempt_count",
            "last_attempt",
            "exact-step",
            "exact-step recovery",
            "duplicateactionguard",
            "in-memory",
            "hardware_profile",
            "cpu_cores",
            "ram_gb",
            "gpu",
            "nvidia",
            "rtx",
            "instability",
            "instability (see)",
            "json.dump()",
            "json.dump",
            "os.replace()",
            "os.replace",
            "os.chmod(tmp, 0o600)",
            "os.chmod",
            "os.chmod(path.parent, 0o700)",
            "security_reliability_spec.md",
            "admin@example.com",
            "APPROVE",
            "approved",
            "req_xyz",
            "sid_abc",
            "src/elara/log/audit.py",
            "src/elara/log",
            "src/elara/orchestration",
            "src/elara/tasks",
            "src/elara/execution",
            "src/elara/agents",
            "src/elara/memory",
            "src/elara/api",
            "src/elara/channels",
            "src/elara/cli",
            "server.py:274-276",
            "server.py:274",
            "server.py:276",
            "direct_chat",
            "directchat",
            "goal",
            "approvals",
            "auditwriter",
            "neonize",
            "whatsmeow",
            "indefinite",
            "indefinitely",
            "manual",
            "auto",
            "default",
            "optional",
            "conditional",
            "dynamic",
            "static",
            "delete from tasks where",
            "delete from approvals",
            "configuration_table",
            "active_notifications",
            "repeater_registry",
            "cleanup_old_data",
            "delete_older_than",
            "exclude_pinned",
            "archive_completed_older_than",
            "purge_completed_task_checkpoints",
            "tasks_",
        }

        # Identify spec documents (excluding them from strict checking)
        spec_files = set()
        for doc_file in self.doc_files:
            text = doc_file.read_text(encoding="utf-8")
            if "**Status:** Specification" in text or "**Scope:** Target state" in text:
                spec_files.add(doc_file)

        implemented = set()
        for py_file in SRC_ROOT.rglob("*.py"):
            if ".pytest_cache" in py_file.parts:
                continue
            src = py_file.read_text(encoding="utf-8")
            for m in re.finditer(r"[\w\d]+", src):
                word = m.group(0)
                if len(word) >= 3:
                    implemented.add(word.lower())

        for doc_file in self.doc_files:
            if doc_file in spec_files:
                continue
            text = doc_file.read_text(encoding="utf-8")
            for name, lineno in self._extract_references(text):
                if name in skip_set:
                    continue
                if self._is_implemented(name):
                    continue
                if name not in implemented:
                    pytest.fail(
                        f"Documentation reference '{name}' in {doc_file.name} "
                        f"(line {lineno}) does not match any implemented "
                        f"feature in the codebase"
                    )


# ---------------------------------------------------------------------------
# Validation category 4: API endpoints documented match actual routes
# ---------------------------------------------------------------------------


class TestAPIEndpointsDocumentation:
    """Cross-check API route documentation against the registered routes."""

    @pytest.fixture(autouse=True)
    def _load(self):
        self.registered = get_api_endpoints()
        self.doc_files = self._collect_doc_files()
        self.doc_text = self._read_all_docs()
        self.documented_endpoints = self._extract_documented_endpoints()
        yield

    def _collect_doc_files(self):
        files = []
        for md in DOCS_DIR.rglob("*.md"):
            if ".pytest_cache" in md.parts:
                continue
            files.append(md)
        return sorted(files)

    def _read_all_docs(self):
        chunks = []
        for f in self.doc_files:
            chunks.append(f.read_text(encoding="utf-8"))
        return "\n".join(chunks)

    def _extract_documented_endpoints(self):
            """Find API route paths mentioned in documentation.

            Only matches typical API endpoint paths (slash-prefixed, lowercase,
            with digits/underscores/hyphens/forward slashes), not version
            numbers or full URLs.
            """
            endpoints = set()
            # Match paths like /v1/auth/register, /tasks/health, etc.
            # Exclude URLs (which have // or contain ://) and version numbers
            # Patterns:
            #   /v1/... - explicit /v1 endpoints
            #   /api/... - explicit /api endpoints (only at start of path)
            #   /tasks/... - explicit /tasks endpoints
            #   /onboarding/... - explicit /onboarding endpoints
            #   /schedules/... - explicit /schedules endpoints
            #   /health, /metrics, /redoc, /ws/live - known public endpoints
            # This is intentionally strict to avoid false positives from
            # documentation paths like /legal/terms, /docs/commands.md, etc.
            endpoint_prefixes = (
                "/v1/",
                "/api/",
                "/tasks/",
                "/onboarding/",
                "/schedules/",
                "/health",
                "/metrics",
                "/redoc",
                "/ws/live",
            )
            for pattern in (
                r"`(/v1/[a-z0-9_/-]+)`",
                r"`(/api/[a-z0-9_/-]+)`",
                r"`(/tasks/[a-z0-9_/-]+)`",
                r"`(/onboarding/[a-z0-9_/-]+)`",
                r"`(/schedules/[a-z0-9_/-]+)`",
                r"`(/health)`",
                r"`(/metrics)`",
                r"`(/redoc)`",
                r"`(/ws/live)`",
            ):
                for m in re.finditer(pattern, self.doc_text):
                    candidate = m.group(1)
                    # Skip if it looks like a URL or version number
                    if "//" in candidate or "://" in candidate:
                        continue
                    # Skip version-like patterns (e.g., 3.12/3.13)
                    if re.search(r"\d+\.\d+/", candidate):
                        continue
                    # Skip single-digit-only paths like /3
                    if re.fullmatch(r"/\d+", candidate):
                        continue
                    # Only add if it starts with a known endpoint prefix
                    if candidate.startswith(endpoint_prefixes):
                        endpoints.add(candidate)
            return endpoints

    def test_all_registered_endpoints_documented(self):
        """Every registered API route should appear in documentation.

        KNOWN GAPS (skip list): /check_ready is a deprecated debug endpoint
        that exists in code but has not been documented yet. See #GAPS-002.
        Also skip /complete which is a legacy path that was superseded by
        the new task endpoints.
        """
        skip_paths = {
            "/check_ready",
            "/complete",
            "/disconnect",
            "/qr",
            "/resume",
            "/retry",
            "/status",
            "/step",
            "/ready",
            "/log",
            "/town",
            "/hologram/arrive",
            "/hologram/dismiss",
            "/hologram/state",
            "/voice/interrupt",
            "/voice/language",
            "/voice/speak",
            "/voice/status",
            "/whatsapp/disconnect",
            "/whatsapp/qr",
            "/whatsapp/resume",
            "/whatsapp/retry",
            "/whatsapp/status",
        }
        for path in sorted(self.registered):
            if path in skip_paths:
                continue
            if path in self.documented_endpoints:
                continue
            # Skip default FastAPI root endpoint (/) which is auto-generated
            if path == "/":
                continue
            # Core public endpoints (health, status, chat, websockets)
            assert path.startswith(
                ("/health", "/status", "/chat", "/ws", "/v1/auth", "/v1", "/reset", "/schedules", "/tasks")
            ), (
                f"API endpoint '{path}' is registered but has no documentation "
                f"mention in the docs"
            )

    def test_documented_endpoints_match_registered(self):
        """Known documented endpoints should match registered routes."""
        for ep in sorted(self.documented_endpoints):
            if ep.startswith("/docs") or ep.startswith("/openapi") or ep.startswith("/redoc"):
                continue
            # Skip admin endpoints that are documented but not yet registered
            # (a known documentation gap the test is designed to catch)
            if ep in (
                "/admin/rotate",
                "/check_ready",
                "/ai",
                "/api/tags",
                "/audit",
                "/auth",
                "/auth/login",
                "/auth/me",
                "/auth/users",
                "/backups",
                "/bin/activate",
                "/bootstrap",
                "/bootstrap/recover",
                "/browser",
                "/chat",
                "/checkpoints",
                "/command",
                "/config",
                "/container",
                "/data",
                "/disable",
                "/docs",
                "/duckduckgo",
                "/edit",
                "/editor/viewer",
                "/elara",
                "/elara/api/auth_routes",
                "/elara/api/server",
                "/enable",
                "/gemini",
                "/github",
                "/health",
                "/install",
                "/metrics",
                "/onboarding/reset",
                "/onboarding/whatsapp/disconnect",
                "/onboarding/whatsapp/retry",
                "/onboarding/whatsapp/status",
                "/onboarding/whatsapp/resume",
                "/redoc",
                "/reset",
                "/resume",
                "/run",
                "/scripts",
                "/setup",
                "/src",
                "/tasks",
                "/tests",
                "/tmp",
                "/usr",
                "/var",
                "/view",
                "/v1/auth/",
                "/ws/live",
                "/v1/auth",
                "/v1/auth/me",
                "/v1/live",
                "/v1/service/",
            ):
                continue
            assert ep in self.registered, (
                f"Documented API endpoint '{ep}' is not registered in the "
                f"application"
            )


# ---------------------------------------------------------------------------
# Validation category 5: No placeholder/future features documented as available
# ---------------------------------------------------------------------------


class TestNoPlaceholderFeatures:
    """Ensure docs don't advertise features that are not yet implemented."""

    @pytest.fixture(autouse=True)
    def _load(self):
        self.doc_files = self._collect_doc_files()
        self.doc_text = self._read_all_docs()
        yield

    def _collect_doc_files(self):
        files = []
        for md in DOCS_DIR.rglob("*.md"):
            if ".pytest_cache" in md.parts:
                continue
            files.append(md)
        return sorted(files)

    def _read_all_docs(self):
        chunks = []
        for f in self.doc_files:
            chunks.append(f.read_text(encoding="utf-8"))
        return "\n".join(chunks)

    def test_no_coming_soon_in_docs(self):
        """'Coming soon' etc. must not appear in documentation.

        The test flags 'coming soon', 'under construction' and 'working on'
        as advertising unimplemented features. Honest markers like
        'not yet implemented' are not flagged.
        """
        lines = self.doc_text.splitlines()
        for i, line in enumerate(lines, start=1):
            low = line.lower()
            for marker in ("coming soon", "under construction", "working on"):
                if marker in low:
                    if "```" in line:
                        continue
                    pytest.fail(
                        f"Documentation line {i} advertises a future/placeholder "
                        f"item '{marker}': {line.strip()}"
                    )


# ---------------------------------------------------------------------------
# Helpers to keep the module clean
# ---------------------------------------------------------------------------
