from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


class BrowserNavigateTool(Tool):
    """Navigate to a URL in the browser and return page content."""
    name = "browser_navigate"
    description = "Navigate to a URL and return the page content as text."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
    ) -> None:
        self.headless = headless
        self.timeout = timeout

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="url",
                    type="string",
                    description="URL to navigate to (http/https).",
                    required=True,
                ),
                ToolParameter(
                    name="wait_for",
                    type="string",
                    description="Optional CSS selector to wait for before returning.",
                    required=False,
                ),
                ToolParameter(
                    name="screenshot",
                    type="boolean",
                    description="Whether to take a screenshot after navigation.",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        url: str = "",
        wait_for: str | None = None,
        screenshot: bool = False,
        **arguments: Any,
    ) -> ToolResult:
        if not url.strip():
            return ToolResult(
                success=False,
                output="",
                error="URL cannot be empty",
            )

        try:
            # Use playwright if available, fallback to curl for basic fetching
            import importlib
            playwright_spec = importlib.util.find_spec("playwright")
            if playwright_spec is not None:
                from playwright.sync_api import sync_playwright

                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    page = browser.new_page()
                    page.goto(url, timeout=self.timeout * 1000)

                    if wait_for:
                        page.wait_for_selector(wait_for, timeout=self.timeout * 1000)

                    content = page.content()

                    if screenshot:
                        screenshot_path = Path.cwd() / "browser_screenshot.png"
                        page.screenshot(path=str(screenshot_path))

                    browser.close()

                    return ToolResult(
                        success=True,
                        output=content[:50000],  # Limit output size
                    )
            else:
                # Fallback to curl
                result = subprocess.run(
                    ["curl", "-s", "-L", "-m", str(self.timeout), url],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    check=False,
                )
                if result.returncode != 0:
                    return ToolResult(
                        success=False,
                        output="",
                        error=f"curl failed: {result.stderr}",
                    )
                return ToolResult(
                    success=True,
                    output=result.stdout[:50000],
                )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser navigation failed: {exc}",
            )


class BrowserClickTool(Tool):
    """Click an element on the page."""
    name = "browser_click"
    description = "Click an element on the current page using a CSS selector."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
    ) -> None:
        self.headless = headless
        self.timeout = timeout

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="selector",
                    type="string",
                    description="CSS selector of the element to click.",
                    required=True,
                ),
            ),
        )

    def execute(
        self,
        selector: str = "",
        **arguments: Any,
    ) -> ToolResult:
        if not selector.strip():
            return ToolResult(
                success=False,
                output="",
                error="Selector cannot be empty",
            )

        try:
            import importlib
            playwright_spec = importlib.util.find_spec("playwright")
            if playwright_spec is None:
                return ToolResult(
                    success=False,
                    output="",
                    error="playwright not installed. Install with: pip install playwright && playwright install",
                )

            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()
                # Navigate to a default page if needed, or assume page is already loaded
                # This is a simplified implementation - in practice you'd need page state management
                page.click(selector, timeout=5000)
                browser.close()

                return ToolResult(
                    success=True,
                    output=f"Clicked element: {selector}",
                )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser click failed: {exc}",
            )


class BrowserTypeTool(Tool):
    """Type text into an input field."""
    name = "browser_type"
    description = "Type text into an input field using a CSS selector."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
    ) -> None:
        self.headless = headless
        self.timeout = timeout

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="selector",
                    type="string",
                    description="CSS selector of the input element.",
                    required=True,
                ),
                ToolParameter(
                    name="text",
                    type="string",
                    description="Text to type into the field.",
                    required=True,
                ),
            ),
        )

    def execute(
        self,
        selector: str = "",
        text: str = "",
        **arguments: Any,
    ) -> ToolResult:
        if not selector.strip():
            return ToolResult(
                success=False,
                output="",
                error="Selector cannot be empty",
            )

        try:
            import importlib
            playwright_spec = importlib.util.find_spec("playwright")
            if playwright_spec is None:
                return ToolResult(
                    success=False,
                    output="",
                    error="playwright not installed. Install with: pip install playwright && playwright install",
                )

            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()
                page.fill(selector, text, timeout=5000)
                browser.close()

                return ToolResult(
                    success=True,
                    output=f"Typed into {selector}",
                )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser type failed: {exc}",
            )


class BrowserScreenshotTool(Tool):
    """Take a screenshot of the current page."""
    name = "browser_screenshot"
    description = "Take a screenshot of the current page."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
    ) -> None:
        self.headless = headless
        self.timeout = timeout

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="path",
                    type="string",
                    description="Path to save the screenshot (default: screenshot.png).",
                    required=False,
                ),
                ToolParameter(
                    name="full_page",
                    type="boolean",
                    description="Whether to capture the full page (default: true).",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        path: str = "screenshot.png",
        full_page: bool = True,
        **arguments: Any,
    ) -> ToolResult:
        try:
            import importlib
            playwright_spec = importlib.util.find_spec("playwright")
            if playwright_spec is None:
                return ToolResult(
                    success=False,
                    output="",
                    error="playwright not installed. Install with: pip install playwright && playwright install",
                )

            from playwright.sync_api import sync_playwright
            from pathlib import Path

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()
                # In a real implementation, you'd need to navigate to a page first
                page.screenshot(path=path, full_page=full_page)
                browser.close()

                return ToolResult(
                    success=True,
                    output=f"Screenshot saved to {path}",
                )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser screenshot failed: {exc}",
            )


class BrowserExtractTool(Tool):
    """Extract text content from the page using a selector."""
    name = "browser_extract"
    description = "Extract text content from elements matching a CSS selector."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
    ) -> None:
        self.headless = headless
        self.timeout = timeout

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="selector",
                    type="string",
                    description="CSS selector of elements to extract.",
                    required=True,
                ),
                ToolParameter(
                    name="attribute",
                    type="string",
                    description="Optional attribute to extract (default: textContent).",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        selector: str = "",
        attribute: str = "textContent",
        **arguments: Any,
    ) -> ToolResult:
        if not selector.strip():
            return ToolResult(
                success=False,
                output="",
                error="Selector cannot be empty",
            )

        try:
            import importlib
            playwright_spec = importlib.util.find_spec("playwright")
            if playwright_spec is None:
                return ToolResult(
                    success=False,
                    output="",
                    error="playwright not installed. Install with: pip install playwright && playwright install",
                )

            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()
                elements = page.query_selector_all(selector)
                results = []
                for el in elements:
                    if attribute == "textContent":
                        results.append(el.text_content())
                    else:
                        results.append(el.get_attribute(attribute))
                browser.close()

                return ToolResult(
                    success=True,
                    output="\n".join(filter(None, results)),
                )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser extract failed: {exc}",
            )
