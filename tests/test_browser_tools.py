import pytest
from unittest.mock import MagicMock

from elara.tools.browser import (
    BrowserNavigateTool,
    BrowserClickTool,
    BrowserTypeTool,
    BrowserScreenshotTool,
    BrowserExtractTool,
)
from elara.tools.registry import ToolRegistry


class TestBrowserNavigateTool:
    def test_schema(self) -> None:
        tool = BrowserNavigateTool()
        schema = tool.schema
        assert schema.name == "browser_navigate"
        assert len(schema.parameters) == 3
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"url", "wait_for", "screenshot"}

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
        assert len(schema.parameters) == 1
        assert schema.parameters[0].name == "selector"

    def test_execute_empty_selector(self) -> None:
        tool = BrowserClickTool()
        result = tool.execute(selector="")
        assert result.success is False
        assert "Selector cannot be empty" in result.error


class TestBrowserTypeTool:
    def test_schema(self) -> None:
        tool = BrowserTypeTool()
        schema = tool.schema
        assert schema.name == "browser_type"
        assert len(schema.parameters) == 2
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"selector", "text"}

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
        assert len(schema.parameters) == 2
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"path", "full_page"}


class TestBrowserExtractTool:
    def test_schema(self) -> None:
        tool = BrowserExtractTool()
        schema = tool.schema
        assert schema.name == "browser_extract"
        assert len(schema.parameters) == 2
        param_names = {p.name for p in schema.parameters}
        assert param_names == {"selector", "attribute"}

    def test_execute_empty_selector(self) -> None:
        tool = BrowserExtractTool()
        result = tool.execute(selector="")
        assert result.success is False
        assert "Selector cannot be empty" in result.error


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

        approval_manager = None  # We'll test the approval gate logic directly
        validator = ToolDecisionValidator(registry=registry)
        executor = ToolExecutor(registry=registry)
        
        runner = ToolDecisionRunner(
            validator=validator,
            executor=executor,
            approval_manager=None,  # No approval manager = no approval gate
        )

        decision = ToolDecision(
            action="tool",
            tool_name="browser_click",
            arguments={"selector": "button"},
        )
        # Without approval_manager, controlled tools should still execute (no approval gate)
        # but safety policy will block without approval
        result = runner.run(decision)
        # Should fail because safety policy requires approval
        assert result.success is False
        assert "requires explicit approval" in result.error

    def test_browser_click_requires_approval_with_manager(self) -> None:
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
        assert "APPROVAL_REQUIRED" in result.error
        assert "browser_click" in result.error
