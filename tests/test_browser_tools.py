import pytest
from unittest.mock import MagicMock, patch

from elara.tools.browser import (
    BrowserNavigateTool,
    BrowserClickTool,
    BrowserTypeTool,
    BrowserScreenshotTool,
    BrowserExtractTool,
    BrowserScrollTool,
    BrowserBackTool,
    BrowserForwardTool,
    BrowserPressTool,
    BrowserGetImagesTool,
    BrowserVisionTool,
    BrowserConsoleTool,
    BrowserCDPTool,
    BrowserDialogTool,
    BrowserExecTool,
    BrowserVaultTool,
    BrowserSessionTool,
    browser_execution_context,
    get_or_create_session,
    close_session,
)
from elara.tools.registry import ToolRegistry


class TestBrowserNavigateTool:
    def test_schema(self) -> None:
        tool = BrowserNavigateTool()
        schema = tool.schema
        assert schema.name == "browser_navigate"
        assert len(schema.parameters) == 4
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"url", "wait_for", "screenshot", "session_id"}

    def test_execute_empty_url(self) -> None:
        tool = BrowserNavigateTool()
        result = tool.execute(url="")
        assert result.success is False
        assert "URL cannot be empty" in result.error


class TestBrowserClickTool:
    def test_schema(self) -> None:
        tool = BrowserClickTool()
        schema = tool.schema
        assert schema.name == "browser_click"
        assert len(schema.parameters) == 2
        assert schema.parameters[0].name == "selector"

    def test_execute_empty_selector(self) -> None:
        tool = BrowserClickTool()
        result = tool.execute(selector="", text="test")
        assert result.success is False
        assert "Selector cannot be empty" in result.error


class TestBrowserTypeTool:
    def test_schema(self) -> None:
        tool = BrowserTypeTool()
        schema = tool.schema
        assert schema.name == "browser_type"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"selector", "text", "session_id"}

    def test_execute_empty_selector(self) -> None:
        tool = BrowserTypeTool()
        result = tool.execute(selector="", text="test")
        assert result.success is False
        assert "Selector cannot be empty" in result.error


class TestBrowserScreenshotTool:
    def test_schema(self) -> None:
        tool = BrowserScreenshotTool()
        schema = tool.schema
        assert schema.name == "browser_screenshot"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"path", "full_page", "session_id"}


class TestBrowserExtractTool:
    def test_schema(self) -> None:
        tool = BrowserExtractTool()
        schema = tool.schema
        assert schema.name == "browser_extract"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"selector", "attribute", "session_id"}

    def test_execute_empty_selector(self) -> None:
        tool = BrowserExtractTool()
        result = tool.execute(selector="")
        assert result.success is False
        assert "Selector cannot be empty" in result.error


# =============================================================================
# New Browser Tools Tests (Phase 4)
# =============================================================================

class TestBrowserScrollTool:
    def test_schema(self) -> None:
        tool = BrowserScrollTool()
        schema = tool.schema
        assert schema.name == "browser_scroll"
        assert len(schema.parameters) == 4
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"direction", "amount", "selector", "session_id"}

    def test_execute_invalid_direction(self) -> None:
        tool = BrowserScrollTool()
        # Test that it accepts valid directions
        with patch("elara.tools.browser.get_or_create_session") as mock_session:
            mock_page = MagicMock()
            mock_session.return_value.get_page.return_value = mock_page
            result = tool.execute(direction="down", amount=100)
            # Should not error on valid direction
            assert result.success or "playwright not installed" in (result.error or "")


class TestBrowserBackTool:
    def test_schema(self) -> None:
        tool = BrowserBackTool()
        schema = tool.schema
        assert schema.name == "browser_back"
        assert len(schema.parameters) == 1
        assert schema.parameters[0].name == "session_id"


class TestBrowserForwardTool:
    def test_schema(self) -> None:
        tool = BrowserForwardTool()
        schema = tool.schema
        assert schema.name == "browser_forward"
        assert len(schema.parameters) == 1
        assert schema.parameters[0].name == "session_id"


class TestBrowserPressTool:
    def test_schema(self) -> None:
        tool = BrowserPressTool()
        schema = tool.schema
        assert schema.name == "browser_press"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"key", "selector", "session_id"}

    def test_execute_empty_key(self) -> None:
        tool = BrowserPressTool()
        result = tool.execute(key="")
        assert result.success is False
        assert "Key cannot be empty" in result.error


class TestBrowserGetImagesTool:
    def test_schema(self) -> None:
        tool = BrowserGetImagesTool()
        schema = tool.schema
        assert schema.name == "browser_get_images"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"selector", "include_data_urls", "session_id"}


class TestBrowserVisionTool:
    def test_schema(self) -> None:
        tool = BrowserVisionTool()
        schema = tool.schema
        assert schema.name == "browser_vision"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"prompt", "full_page", "session_id"}

    def test_execute_empty_prompt(self) -> None:
        tool = BrowserVisionTool()
        result = tool.execute(prompt="")
        assert result.success is False
        assert "Prompt cannot be empty" in result.error


class TestBrowserConsoleTool:
    def test_schema(self) -> None:
        tool = BrowserConsoleTool()
        schema = tool.schema
        assert schema.name == "browser_console"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"level", "clear_after", "session_id"}


class TestBrowserCDPTool:
    def test_schema(self) -> None:
        tool = BrowserCDPTool()
        schema = tool.schema
        assert schema.name == "browser_cdp"
        assert len(schema.parameters) == 4
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"domain", "method", "params", "session_id"}

    def test_execute_empty_domain(self) -> None:
        tool = BrowserCDPTool()
        result = tool.execute(domain="", method="test")
        assert result.success is False
        assert "Domain and method are required" in result.error

    def test_execute_empty_method(self) -> None:
        tool = BrowserCDPTool()
        result = tool.execute(domain="Network", method="")
        assert result.success is False
        assert "Domain and method are required" in result.error


class TestBrowserDialogTool:
    def test_schema(self) -> None:
        tool = BrowserDialogTool()
        schema = tool.schema
        assert schema.name == "browser_dialog"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"action", "prompt_text", "session_id"}


class TestBrowserExecTool:
    def test_schema(self) -> None:
        tool = BrowserExecTool()
        schema = tool.schema
        assert schema.name == "browser_exec"
        assert len(schema.parameters) == 2
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"code", "session_id"}

    def test_execute_empty_code(self) -> None:
        tool = BrowserExecTool()
        result = tool.execute(code="")
        assert result.success is False
        assert "Code cannot be empty" in result.error


class TestBrowserVaultTool:
    def test_schema(self) -> None:
        tool = BrowserVaultTool()
        schema = tool.schema
        assert schema.name == "browser_vault"
        assert len(schema.parameters) == 7
        param_names = {p.name for p in schema.parameters}
        assert param_names == {
            "action",
            "site",
            "username",
            "password",
            "field_selector",
            "password_selector",
            "session_id",
        }

    def test_execute_invalid_action(self) -> None:
        tool = BrowserVaultTool()
        result = tool.execute(action="invalid")
        assert result.success is False
        assert "Invalid action" in result.error

    def test_execute_store_missing_params(self) -> None:
        tool = BrowserVaultTool()
        result = tool.execute(action="store", site="https://example.com")
        assert result.success is False
        assert "site, username, and password required for store" in result.error

    def test_execute_retrieve_missing_params(self) -> None:
        tool = BrowserVaultTool()
        result = tool.execute(action="retrieve", site="https://example.com")
        assert result.success is False
        assert "site and username required for retrieve" in result.error

    def test_execute_fill_missing_params(self) -> None:
        tool = BrowserVaultTool()
        result = tool.execute(action="fill", site="https://example.com")
        assert result.success is False
        assert "site and username required for fill" in result.error

    def test_execute_delete_missing_params(self) -> None:
        tool = BrowserVaultTool()
        result = tool.execute(action="delete", site="https://example.com")
        assert result.success is False
        assert "site and username required for delete" in result.error


class TestBrowserSessionTool:
    def test_schema(self) -> None:
        tool = BrowserSessionTool()
        schema = tool.schema
        assert schema.name == "browser_session"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"action", "session_id", "storage_path"}

    def test_execute_invalid_action(self) -> None:
        tool = BrowserSessionTool()
        result = tool.execute(action="invalid")
        assert result.success is False
        assert "Invalid action" in result.error


class TestBrowserToolsSafetyPolicy:
    def test_browser_navigate_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_navigate" in policy.READ_ONLY_TOOLS

    def test_browser_extract_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_extract" in policy.READ_ONLY_TOOLS

    def test_browser_screenshot_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_screenshot" in policy.READ_ONLY_TOOLS

    def test_browser_click_is_controlled_write(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_click" in policy.CONTROLLED_WRITE_TOOLS

    def test_browser_type_is_controlled_write(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_type" in policy.CONTROLLED_WRITE_TOOLS

    # New tools safety policy tests
    def test_browser_scroll_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_scroll" in policy.READ_ONLY_TOOLS

    def test_browser_back_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_back" in policy.READ_ONLY_TOOLS

    def test_browser_forward_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_forward" in policy.READ_ONLY_TOOLS

    def test_browser_get_images_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_get_images" in policy.READ_ONLY_TOOLS

    def test_browser_vision_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_vision" in policy.READ_ONLY_TOOLS

    def test_browser_console_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_console" in policy.READ_ONLY_TOOLS

    def test_browser_cdp_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_cdp" in policy.READ_ONLY_TOOLS

    def test_browser_session_is_read_only(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_session" in policy.READ_ONLY_TOOLS

    def test_browser_press_is_controlled_write(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_press" in policy.CONTROLLED_WRITE_TOOLS

    def test_browser_exec_is_controlled_write(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_exec" in policy.CONTROLLED_WRITE_TOOLS

    def test_browser_vault_is_controlled_write(self) -> None:
        from elara.tools.safety_policy import ToolSafetyPolicy
        policy = ToolSafetyPolicy()
        assert "browser_vault" in policy.CONTROLLED_WRITE_TOOLS


class TestBrowserToolsDecisionRunner:
    def test_browser_click_requires_approval(self) -> None:
        from elara.tools.decision_runner import ToolDecisionRunner
        from elara.tools.decision import ToolDecision
        from elara.tools.approval_manager import ApprovalManager
        from elara.tools.decision_validator import ToolDecisionValidator
        from elara.tools.registry import ToolRegistry
        from elara.tools.executor import ToolExecutor

        # Create registry with browser tools
        registry = ToolRegistry()
        from elara.tools.browser import BrowserClickTool
        registry.register(BrowserClickTool())

        approval_manager = None
        validator = ToolDecisionValidator(registry=registry)
        executor = ToolExecutor(registry=registry)

        runner = ToolDecisionRunner(
            validator=validator,
            executor=executor,
            approval_manager=None,
        )

        decision = ToolDecision(
            action="tool",
            tool_name="browser_click",
            arguments={"selector": "button"},
        )
        result = runner.run(decision)
        assert result.success is False
        assert "CONTROLLED_ACTION_BLOCKED" in result.error

    def test_browser_click_requires_approval_with_manager(self) -> None:
        from elara.tools.decision_runner import ToolDecisionRunner
        from elara.tools.decision import ToolDecision
        from elara.tools.approval_manager import ApprovalManager
        from elara.tools.decision_validator import ToolDecisionValidator
        from elara.tools.registry import ToolRegistry
        from elara.tools.executor import ToolExecutor

        registry = ToolRegistry()
        from elara.tools.browser import BrowserClickTool
        registry.register(BrowserClickTool())

        approval_manager = ApprovalManager()
        validator = ToolDecisionValidator(registry=registry)
        executor = ToolExecutor(registry=registry)

        runner = ToolDecisionRunner(
            validator=validator,
            executor=executor,
            approval_manager=approval_manager,
        )

        decision = ToolDecision(
            action="tool",
            tool_name="browser_click",
            arguments={"selector": "button"},
        )
        result = runner.run(decision)
        assert result.success is False
        assert "CONTROLLED_ACTION_BLOCKED" in result.error
        assert "browser_click" in result.error


class TestBrowserToolsRegistry:
    def test_all_browser_tools_registered(self) -> None:
        """Test that all 16 browser tools can be registered."""
        registry = ToolRegistry()
        from elara.tools.browser import (
            BrowserNavigateTool,
            BrowserClickTool,
            BrowserTypeTool,
            BrowserScreenshotTool,
            BrowserExtractTool,
            BrowserScrollTool,
            BrowserBackTool,
            BrowserForwardTool,
            BrowserPressTool,
            BrowserGetImagesTool,
            BrowserVisionTool,
            BrowserConsoleTool,
            BrowserCDPTool,
            BrowserDialogTool,
            BrowserExecTool,
            BrowserVaultTool,
            BrowserSessionTool,
        )

        tools = [
            BrowserNavigateTool(),
            BrowserClickTool(),
            BrowserTypeTool(),
            BrowserScreenshotTool(),
            BrowserExtractTool(),
            BrowserScrollTool(),
            BrowserBackTool(),
            BrowserForwardTool(),
            BrowserPressTool(),
            BrowserGetImagesTool(),
            BrowserVisionTool(),
            BrowserConsoleTool(),
            BrowserCDPTool(),
            BrowserDialogTool(),
            BrowserExecTool(),
            BrowserVaultTool(),
            BrowserSessionTool(),
        ]

        for tool in tools:
            registry.register(tool)
            assert registry.get(tool.name) is not None

        assert len(registry.list()) == 17

    def test_tool_names_unique(self) -> None:
        """Test that all browser tools have unique names."""
        from elara.tools.browser import (
            BrowserNavigateTool,
            BrowserClickTool,
            BrowserTypeTool,
            BrowserScreenshotTool,
            BrowserExtractTool,
            BrowserScrollTool,
            BrowserBackTool,
            BrowserForwardTool,
            BrowserPressTool,
            BrowserGetImagesTool,
            BrowserVisionTool,
            BrowserConsoleTool,
            BrowserCDPTool,
            BrowserDialogTool,
            BrowserExecTool,
            BrowserVaultTool,
            BrowserSessionTool,
        )

        tools = [
            BrowserNavigateTool(),
            BrowserClickTool(),
            BrowserTypeTool(),
            BrowserScreenshotTool(),
            BrowserExtractTool(),
            BrowserScrollTool(),
            BrowserBackTool(),
            BrowserForwardTool(),
            BrowserPressTool(),
            BrowserGetImagesTool(),
            BrowserVisionTool(),
            BrowserConsoleTool(),
            BrowserCDPTool(),
            BrowserDialogTool(),
            BrowserExecTool(),
            BrowserVaultTool(),
            BrowserSessionTool(),
        ]

        names = [tool.name for tool in tools]
        assert len(names) == len(set(names))  # All unique
        expected_names = {
            "browser_navigate",
            "browser_click",
            "browser_type",
            "browser_screenshot",
            "browser_extract",
            "browser_scroll",
            "browser_back",
            "browser_forward",
            "browser_press",
            "browser_get_images",
            "browser_vision",
            "browser_console",
            "browser_cdp",
            "browser_dialog",
            "browser_exec",
            "browser_vault",
            "browser_session",
        }
        assert set(names) == expected_names

class TestBrowserSessionPathSafety:
    def test_rejects_path_traversal_session_id(self) -> None:
        tool = BrowserSessionTool()
        with browser_execution_context("user-a"):
            result = tool.execute(action="create", session_id="../outside")
        assert result.success is False
        assert "Invalid browser session ID" in (result.error or "")

    def test_rejects_absolute_storage_path_outside_browser_root(self, tmp_path) -> None:
        tool = BrowserSessionTool()
        with browser_execution_context("user-a"):
            result = tool.execute(
                action="create",
                session_id="safe-session",
                storage_path=str(tmp_path / "outside"),
            )
        assert result.success is False
        assert "inside .elara_browser_sessions" in (result.error or "")


class TestBrowserSessionUserIsolation:
    def test_same_session_id_is_isolated_between_users(self, tmp_path, monkeypatch) -> None:
        import elara.tools.browser as browser

        monkeypatch.setattr(
            browser,
            "_BROWSER_STORAGE_ROOT",
            tmp_path / ".elara_browser_sessions",
        )
        with browser_execution_context("user-a@example.test"):
            user_a_session = get_or_create_session("default")
        with browser_execution_context("user-b@example.test"):
            user_b_session = get_or_create_session("default")

        assert user_a_session is not user_b_session
        assert user_a_session.storage_path != user_b_session.storage_path
        assert user_a_session.storage_path.name != user_b_session.storage_path.name

        with browser_execution_context("user-a@example.test"):
            close_session("default")
        with browser_execution_context("user-b@example.test"):
            assert get_or_create_session("default") is user_b_session
            close_session("default")

    def test_browser_session_requires_authenticated_identity(self) -> None:
        with pytest.raises(ValueError, match="Authenticated user identity is required"):
            get_or_create_session("default")


class TestBrowserSessionExecutorIdentity:
    def test_executor_requires_and_passes_authenticated_user(self) -> None:
        from elara.tools.executor import ToolExecutor
        from elara.tools.registry import ToolRegistry

        registry = ToolRegistry()
        registry.register(BrowserSessionTool())
        executor = ToolExecutor(registry)

        denied = executor.execute("browser_session", {"action": "list"})
        assert denied.success is False
        assert "Authenticated user identity is required" in (denied.error or "")

        allowed = executor.execute(
            "browser_session",
            {"action": "list"},
            user_id="user-a@example.test",
        )
        assert allowed.success is True
