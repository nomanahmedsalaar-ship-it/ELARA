from __future__ import annotations

import asyncio
import contextvars
import hashlib
import base64
import json
import os
import re
import subprocess
from pathlib import Path
from contextlib import contextmanager
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


# =============================================================================
# Browser Session Manager (for persistent sessions)
# =============================================================================

_BROWSER_STORAGE_ROOT = (Path.cwd() / ".elara_browser_sessions").resolve()
_BROWSER_USER_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar("elara_browser_user_id", default=None)


@contextmanager
def browser_execution_context(user_id: str | None):
    """Bind a verified transport identity to this tool call only."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("Authenticated user identity is required for browser tools")
    token = _BROWSER_USER_ID.set(user_id.strip())
    try:
        yield
    finally:
        _BROWSER_USER_ID.reset(token)


def _browser_owner() -> tuple[str, Path]:
    user_id = _BROWSER_USER_ID.get()
    if not user_id:
        raise ValueError("Authenticated user identity is required for browser tools")
    owner_key = hashlib.sha256(user_id.encode("utf-8")).hexdigest()
    return owner_key, _BROWSER_STORAGE_ROOT / owner_key


_SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _validate_session_id(session_id: str) -> str:
    """Accept only opaque filename-safe browser session identifiers."""
    if not isinstance(session_id, str) or not _SESSION_ID_PATTERN.fullmatch(session_id):
        raise ValueError("Invalid browser session ID")
    return session_id


def _resolve_storage_path(storage_path: Path | None, owner_root: Path) -> Path:
    """Keep browser state files inside the authenticated user's storage root."""
    owner_root.mkdir(parents=True, exist_ok=True)
    candidate = (storage_path or owner_root).expanduser().resolve()
    try:
        candidate.relative_to(owner_root.resolve())
    except ValueError as exc:
        raise ValueError("Browser storage path must be inside .elara_browser_sessions") from exc
    return candidate


class BrowserSession:
    """Persistent browser session with disk serialization."""

    def __init__(
        self,
        session_id: str,
        storage_path: Path | None = None,
        headless: bool = True,
        timeout: int = 30,
    ) -> None:
        self.session_id = _validate_session_id(session_id)
        _, owner_root = _browser_owner()
        self.storage_path = _resolve_storage_path(storage_path, owner_root)
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.headless = headless
        self.timeout = timeout
        self._browser = None
        self._context = None
        self._page = None
        self._playwright = None
        self._initialized = False

    @property
    def session_file(self) -> Path:
        return self.storage_path / f"{self.session_id}.json"

    def _get_playwright(self):
        """Lazy import playwright."""
        import importlib
        playwright_spec = importlib.util.find_spec("playwright")
        if playwright_spec is None:
            raise RuntimeError("playwright not installed. Install with: pip install playwright && playwright install")
        from playwright.sync_api import sync_playwright
        return sync_playwright()

    def initialize(self) -> None:
        """Initialize the browser session."""
        if self._initialized:
            return
        self._playwright = self._get_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=self.headless)
        self._context = self._browser.new_context()
        self._page = self._context.new_page()
        self._initialized = True

    def get_page(self):
        """Get the current page, initializing if needed."""
        if not self._initialized:
            self.initialize()
        return self._page

    def save_state(self) -> None:
        """Save session state to disk (cookies, localStorage, etc.)."""
        if not self._initialized or not self._context:
            return
        try:
            state = self._context.storage_state()
            self.session_file.write_text(json.dumps(state, indent=2))
        except Exception:
            pass  # Best effort

    def load_state(self) -> bool:
        """Load session state from disk. Returns True if loaded successfully."""
        if not self.session_file.exists():
            return False
        try:
            state = json.loads(self.session_file.read_text())
            if self._context:
                self._context.add_cookies(state.get("cookies", []))
                # Note: localStorage/sessionStorage restore would need page evaluation
            return True
        except Exception:
            return False

    def close(self) -> None:
        """Close the browser session and save state."""
        self.save_state()
        if self._page:
            self._page.close()
        if self._context:
            self._context.close()
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
        self._initialized = False

    def __enter__(self):
        self.initialize()
        self.load_state()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


# Global session registry
_sessions: dict[tuple[str, str], BrowserSession] = {}


def get_or_create_session(
    session_id: str = "default",
    storage_path: Path | None = None,
    headless: bool = True,
    timeout: int = 30,
) -> BrowserSession:
    """Get or create a persistent browser session."""
    session_id = _validate_session_id(session_id)
    owner_key, owner_root = _browser_owner()
    session_key = (owner_key, session_id)
    safe_storage_path = _resolve_storage_path(storage_path, owner_root)
    if session_key not in _sessions:
        _sessions[session_key] = BrowserSession(
            session_id=session_id,
            storage_path=safe_storage_path,
            headless=headless,
            timeout=timeout,
        )
    return _sessions[session_key]


def close_session(session_id: str = "default") -> None:
    """Close and remove a session."""
    session_id = _validate_session_id(session_id)
    owner_key, _ = _browser_owner()
    session_key = (owner_key, session_id)
    if session_key in _sessions:
        _sessions[session_key].close()
        del _sessions[session_key]


def close_all_sessions() -> None:
    """Close only the authenticated user's browser sessions."""
    owner_key, _ = _browser_owner()
    for key, session in list(_sessions.items()):
        if key[0] == owner_key:
            session.close()
            del _sessions[key]


# =============================================================================
# Existing Browser Tools (from Phase 1)
# =============================================================================

class BrowserNavigateTool(Tool):
    """Navigate to a URL in the browser and return page content."""
    name = "browser_navigate"
    description = "Navigate to a URL and return the page content as text."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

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
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        url: str = "",
        wait_for: str | None = None,
        screenshot: bool = False,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        if not url.strip():
            return ToolResult(
                success=False,
                output="",
                error="URL cannot be empty",
            )

        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()
            page.goto(url, timeout=self.timeout * 1000)

            if wait_for:
                page.wait_for_selector(wait_for, timeout=self.timeout * 1000)

            content = page.content()

            if screenshot:
                screenshot_path = Path.cwd() / f"browser_screenshot_{session_id}.png"
                page.screenshot(path=str(screenshot_path))

            return ToolResult(
                success=True,
                output=content[:50000],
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
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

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
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        selector: str = "",
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        if not selector.strip():
            return ToolResult(
                success=False,
                output="",
                error="Selector cannot be empty",
            )

        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()
            page.click(selector, timeout=self.timeout * 1000)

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
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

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
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        selector: str = "",
        text: str = "",
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        if not selector.strip():
            return ToolResult(
                success=False,
                output="",
                error="Selector cannot be empty",
            )

        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()
            page.fill(selector, text, timeout=self.timeout * 1000)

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
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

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
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        path: str = "screenshot.png",
        full_page: bool = True,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()
            page.screenshot(path=path, full_page=full_page)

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
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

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
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        selector: str = "",
        attribute: str = "textContent",
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        if not selector.strip():
            return ToolResult(
                success=False,
                output="",
                error="Selector cannot be empty",
            )

        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()
            elements = page.query_selector_all(selector)
            results = []
            for el in elements:
                if attribute == "textContent":
                    results.append(el.text_content())
                else:
                    results.append(el.get_attribute(attribute))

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


# =============================================================================
# New Browser Tools (Phase 4)
# =============================================================================

class BrowserScrollTool(Tool):
    """Scroll the page up or down."""
    name = "browser_scroll"
    description = "Scroll the page vertically or horizontally."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="direction",
                    type="string",
                    description="Scroll direction: 'down', 'up', 'left', 'right'.",
                    required=True,
                ),
                ToolParameter(
                    name="amount",
                    type="integer",
                    description="Pixels to scroll (default: 500).",
                    required=False,
                ),
                ToolParameter(
                    name="selector",
                    type="string",
                    description="Optional CSS selector of element to scroll within.",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        direction: str = "down",
        amount: int = 500,
        selector: str | None = None,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()

            if selector:
                element = page.query_selector(selector)
                if not element:
                    return ToolResult(success=False, output="", error=f"Element not found: {selector}")
                if direction in ("down", "up"):
                    delta = amount if direction == "down" else -amount
                    element.evaluate(f"el => el.scrollBy(0, {delta})")
                else:
                    delta = amount if direction == "right" else -amount
                    element.evaluate(f"el => el.scrollBy({delta}, 0)")
            else:
                if direction in ("down", "up"):
                    delta = amount if direction == "down" else -amount
                    page.evaluate(f"window.scrollBy(0, {delta})")
                else:
                    delta = amount if direction == "right" else -amount
                    page.evaluate(f"window.scrollBy({delta}, 0)")

            return ToolResult(
                success=True,
                output=f"Scrolled {direction} by {amount}px",
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser scroll failed: {exc}",
            )


class BrowserBackTool(Tool):
    """Navigate back in browser history."""
    name = "browser_back"
    description = "Go back to the previous page in browser history."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()
            page.go_back(timeout=self.timeout * 1000)
            return ToolResult(
                success=True,
                output="Navigated back",
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser back failed: {exc}",
            )


class BrowserForwardTool(Tool):
    """Navigate forward in browser history."""
    name = "browser_forward"
    description = "Go forward to the next page in browser history."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()
            page.go_forward(timeout=self.timeout * 1000)
            return ToolResult(
                success=True,
                output="Navigated forward",
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser forward failed: {exc}",
            )


class BrowserPressTool(Tool):
    """Press a keyboard key or key combination."""
    name = "browser_press"
    description = "Press a keyboard key or key combination (e.g., 'Enter', 'Control+A', 'Tab')."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="key",
                    type="string",
                    description="Key to press (e.g., 'Enter', 'Tab', 'Escape', 'Control+A').",
                    required=True,
                ),
                ToolParameter(
                    name="selector",
                    type="string",
                    description="Optional CSS selector to focus before pressing key.",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        key: str = "",
        selector: str | None = None,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        if not key.strip():
            return ToolResult(
                success=False,
                output="",
                error="Key cannot be empty",
            )

        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()

            if selector:
                element = page.query_selector(selector)
                if not element:
                    return ToolResult(success=False, output="", error=f"Element not found: {selector}")
                element.focus()
                element.press(key)
            else:
                page.keyboard.press(key)

            return ToolResult(
                success=True,
                output=f"Pressed key: {key}",
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser press failed: {exc}",
            )


class BrowserGetImagesTool(Tool):
    """Get all images from the current page."""
    name = "browser_get_images"
    description = "Extract all image URLs and metadata from the current page."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="selector",
                    type="string",
                    description="Optional CSS selector to filter images (default: 'img').",
                    required=False,
                ),
                ToolParameter(
                    name="include_data_urls",
                    type="boolean",
                    description="Whether to include data URLs (default: false).",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        selector: str = "img",
        include_data_urls: bool = False,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()

            images = page.evaluate(f"""
                () => {{
                    const imgs = document.querySelectorAll('{selector}');
                    return Array.from(imgs).map(img => {{
                        return {{
                            src: img.src,
                            alt: img.alt || '',
                            width: img.naturalWidth || img.width,
                            height: img.naturalHeight || img.height,
                            id: img.id || '',
                            className: img.className || '',
                        }};
                    }});
                }}
            """)

            if not include_data_urls:
                images = [img for img in images if not img["src"].startswith("data:")]

            return ToolResult(
                success=True,
                output=json.dumps(images, indent=2),
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser get_images failed: {exc}",
            )


class BrowserVisionTool(Tool):
    """Analyze page screenshot with vision (multimodal)."""
    name = "browser_vision"
    description = "Take a screenshot and analyze it with a vision model (requires vision provider)."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="prompt",
                    type="string",
                    description="Prompt for vision analysis (e.g., 'Describe what you see', 'Extract all text').",
                    required=True,
                ),
                ToolParameter(
                    name="full_page",
                    type="boolean",
                    description="Whether to capture full page (default: true).",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        prompt: str = "",
        full_page: bool = True,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        if not prompt.strip():
            return ToolResult(
                success=False,
                output="",
                error="Prompt cannot be empty",
            )

        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()

            # Take screenshot
            screenshot_bytes = page.screenshot(full_page=full_page)

            # Convert to base64
            screenshot_b64 = base64.b64encode(screenshot_bytes).decode("utf-8")

            # Try to use vision via ELARA's brain/provider if available
            # For now, return the screenshot data for external vision processing
            return ToolResult(
                success=True,
                output=json.dumps({
                    "screenshot_base64": screenshot_b64,
                    "prompt": prompt,
                    "note": "Vision analysis requires a multimodal provider. Use the screenshot_base64 with your vision model.",
                }, indent=2),
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser vision failed: {exc}",
            )


class BrowserConsoleTool(Tool):
    """Get browser console logs."""
    name = "browser_console"
    description = "Retrieve browser console messages (logs, errors, warnings)."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="level",
                    type="string",
                    description="Filter by log level: 'all', 'log', 'error', 'warning', 'info', 'debug'.",
                    required=False,
                ),
                ToolParameter(
                    name="clear_after",
                    type="boolean",
                    description="Whether to clear logs after retrieval (default: false).",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        level: str = "all",
        clear_after: bool = False,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()

            # Get console messages via CDP
            logs = page.evaluate("""
                () => {
                    // This is a simplified version - real implementation would use CDP
                    return window.__elara_console_logs || [];
                }
            """)

            # Use CDP for actual console logs
            try:
                cdp_session = page.context.new_cdp_session(page)
                cdp_session.send("Log.enable")
                # Note: CDP Log domain doesn't easily retrieve past logs
                # This is a placeholder for the actual implementation
            except Exception:
                pass

            # For now, return a structured response
            return ToolResult(
                success=True,
                output=json.dumps({
                    "logs": logs,
                    "note": "Full console log capture requires CDP integration. Current logs captured via page evaluation.",
                }, indent=2),
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser console failed: {exc}",
            )


class BrowserCDPTool(Tool):
    """Execute raw Chrome DevTools Protocol commands."""
    name = "browser_cdp"
    description = "Send raw CDP commands to the browser for advanced automation."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="domain",
                    type="string",
                    description="CDP domain (e.g., 'Network', 'Page', 'Runtime', 'DOM').",
                    required=True,
                ),
                ToolParameter(
                    name="method",
                    type="string",
                    description="CDP method (e.g., 'getResourceTree', 'evaluate').",
                    required=True,
                ),
                ToolParameter(
                    name="params",
                    type="object",
                    description="Method parameters as JSON object.",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        domain: str = "",
        method: str = "",
        params: dict | None = None,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        if not domain.strip() or not method.strip():
            return ToolResult(
                success=False,
                output="",
                error="Domain and method are required",
            )

        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()

            cdp_session = page.context.new_cdp_session(page)
            result = cdp_session.send(f"{domain}.{method}", params or {})

            return ToolResult(
                success=True,
                output=json.dumps(result, indent=2, default=str),
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser CDP failed: {exc}",
            )


class BrowserDialogTool(Tool):
    """Handle browser dialogs (alert, confirm, prompt)."""
    name = "browser_dialog"
    description = "Handle JavaScript dialogs: alert, confirm, prompt."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: 'accept', 'dismiss', or 'get_text'.",
                    required=True,
                ),
                ToolParameter(
                    name="prompt_text",
                    type="string",
                    description="Text to enter for prompt dialogs (when action is 'accept').",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "accept",
        prompt_text: str | None = None,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()

            # Set up dialog handler
            dialog_result = {"handled": False, "message": "", "type": ""}

            def handle_dialog(dialog):
                dialog_result["handled"] = True
                dialog_result["message"] = dialog.message
                dialog_result["type"] = dialog.type
                if action == "accept":
                    if prompt_text is not None and dialog.type == "prompt":
                        dialog.accept(prompt_text)
                    else:
                        dialog.accept()
                elif action == "dismiss":
                    dialog.dismiss()
                # For 'get_text', we just read the message

            page.on("dialog", handle_dialog)

            # Wait a bit for dialog to appear
            page.wait_for_timeout(1000)

            page.remove_listener("dialog", handle_dialog)

            if not dialog_result["handled"]:
                return ToolResult(
                    success=False,
                    output="",
                    error="No dialog found",
                )

            return ToolResult(
                success=True,
                output=json.dumps({
                    "type": dialog_result["type"],
                    "message": dialog_result["message"],
                    "action": action,
                }, indent=2),
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser dialog failed: {exc}",
            )


class BrowserExecTool(Tool):
    """Execute Python code in the browser context via PyScript or similar."""
    name = "browser_exec"
    description = "Execute Python code in the browser (requires PyScript or similar runtime)."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="code",
                    type="string",
                    description="Python code to execute in the browser.",
                    required=True,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        code: str = "",
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        if not code.strip():
            return ToolResult(
                success=False,
                output="",
                error="Code cannot be empty",
            )

        try:
            session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
            page = session.get_page()

            # Check if PyScript is available
            has_pyscript = page.evaluate("""
                () => typeof pyodide !== 'undefined' || document.querySelector('script[type="py"]') !== null
            """)

            if not has_pyscript:
                # Inject PyScript if not present
                page.evaluate("""
                    () => {
                        const script = document.createElement('script');
                        script.src = 'https://cdn.jsdelivr.net/pyodide/v0.26.2/full/pyodide.js';
                        document.head.appendChild(script);
                    }
                """)
                page.wait_for_timeout(5000)  # Wait for PyScript to load

            # Execute Python code via Pyodide
            result = page.evaluate(f"""
                async () => {{
                    if (typeof loadPyodide === 'function') {{
                        const pyodide = await loadPyodide();
                        return await pyodide.runPythonAsync(`{code.replace('`', '\\`')}`);
                    }}
                    return "Pyodide not available";
                }}
            """)

            return ToolResult(
                success=True,
                output=str(result),
            )

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser exec failed: {exc}",
            )


# =============================================================================
# Browser Vault Tool (Credential Vault)
# =============================================================================

class BrowserVaultTool(Tool):
    """Secure credential vault for browser automation.
    
    Integrates with ELARA's SecurityEngine for encrypted credential storage.
    Never exposes plaintext credentials in logs or outputs.
    Uses AES-256-GCM encryption with HKDF-SHA256 key derivation.
    """
    name = "browser_vault"
    description = "Manage encrypted credentials for browser automation (login, forms, 2FA)."

    def __init__(
        self,
        headless: bool = True,
        timeout: int = 30,
        session_id: str = "default",
    ) -> None:
        self.headless = headless
        self.timeout = timeout
        self.session_id = session_id

    def _get_security_engine(self):
        """Lazy load SecurityEngine — hard import, fail-closed if cryptography missing."""
        from elara.security import SecurityEngine
        return SecurityEngine()

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: 'store', 'retrieve', 'fill', 'list', 'delete'.",
                    required=True,
                ),
                ToolParameter(
                    name="site",
                    type="string",
                    description="Site/origin (e.g., 'https://github.com').",
                    required=False,
                ),
                ToolParameter(
                    name="username",
                    type="string",
                    description="Username/email for the credential.",
                    required=False,
                ),
                ToolParameter(
                    name="password",
                    type="string",
                    description="Password (only for 'store' action, never logged).",
                    required=False,
                ),
                ToolParameter(
                    name="field_selector",
                    type="string",
                    description="CSS selector for username field (for 'fill' action).",
                    required=False,
                ),
                ToolParameter(
                    name="password_selector",
                    type="string",
                    description="CSS selector for password field (for 'fill' action).",
                    required=False,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Browser session ID (default: 'default').",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "list",
        site: str | None = None,
        username: str | None = None,
        password: str | None = None,
        field_selector: str | None = None,
        password_selector: str | None = None,
        session_id: str = "default",
        **arguments: Any,
    ) -> ToolResult:
        # Validate action
        valid_actions = ("store", "retrieve", "fill", "list", "delete")
        if action not in valid_actions:
            return ToolResult(
                success=False,
                output="",
                error=f"Invalid action. Must be one of: {', '.join(valid_actions)}",
            )

        security = self._get_security_engine()

        try:
            if action == "store":
                if not site or not username or not password:
                    return ToolResult(
                        success=False,
                        output="",
                        error="site, username, and password required for store",
                    )
                security.store_credential(site, username, password)
                return ToolResult(success=True, output=f"Stored credential for {site}")

            elif action == "retrieve":
                if not site or not username:
                    return ToolResult(
                        success=False,
                        output="",
                        error="site and username required for retrieve",
                    )
                pwd = security.retrieve_credential(site, username)
                if pwd:
                    return ToolResult(success=True, output="[REDACTED]")  # Never output password
                return ToolResult(success=False, output="", error="Credential not found")

            elif action == "fill":
                if not site or not username:
                    return ToolResult(
                        success=False,
                        output="",
                        error="site and username required for fill",
                    )
                pwd = security.retrieve_credential(site, username)
                if not pwd:
                    return ToolResult(success=False, output="", error="Credential not found")

                # Fill in the browser
                session = get_or_create_session(session_id, headless=self.headless, timeout=self.timeout)
                page = session.get_page()

                user_sel = field_selector or 'input[type="email"], input[name="username"], input[name="login"], input[id*="user"]'
                pass_sel = password_selector or 'input[type="password"]'

                page.fill(user_sel, username, timeout=5000)
                page.fill(pass_sel, pwd, timeout=5000)

                return ToolResult(success=True, output=f"Filled credentials for {site}")

            elif action == "list":
                creds = security.list_credentials()
                # Never expose passwords
                safe_creds = [{"site": c["site"], "username": c["username"]} for c in creds]
                return ToolResult(success=True, output=json.dumps(safe_creds, indent=2))

            elif action == "delete":
                if not site or not username:
                    return ToolResult(
                        success=False,
                        output="",
                        error="site and username required for delete",
                    )
                security.delete_credential(site, username)
                return ToolResult(success=True, output=f"Deleted credential for {site}")

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser vault failed: {exc}",
            )


# =============================================================================
# Session Management Tools
# =============================================================================

class BrowserSessionTool(Tool):
    """Manage persistent browser sessions."""
    name = "browser_session"
    description = "Create, list, save, load, and close persistent browser sessions."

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
                    name="action",
                    type="string",
                    description="Action: 'create', 'list', 'save', 'load', 'close', 'close_all'.",
                    required=True,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Session ID (default: 'default').",
                    required=False,
                ),
                ToolParameter(
                    name="storage_path",
                    type="string",
                    description="Custom storage path for session data.",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "list",
        session_id: str = "default",
        storage_path: str | None = None,
        **arguments: Any,
    ) -> ToolResult:
        valid_actions = ("create", "list", "save", "load", "close", "close_all")
        if action not in valid_actions:
            return ToolResult(
                success=False,
                output="",
                error=f"Invalid action. Must be one of: {', '.join(valid_actions)}",
            )

        try:
            storage = Path(storage_path) if storage_path else None

            if action == "create":
                session = get_or_create_session(session_id, storage_path=storage, headless=self.headless, timeout=self.timeout)
                session.initialize()
                session.load_state()
                return ToolResult(success=True, output=f"Created session: {session_id}")

            elif action == "list":
                sessions_info = []
                owner_key, owner_root = _browser_owner()
                for (session_owner, sid), session in _sessions.items():
                    if session_owner != owner_key:
                        continue
                    sessions_info.append({
                        "session_id": sid,
                        "initialized": session._initialized,
                        "storage_path": str(session.storage_path),
                    })
                # Also check for saved sessions on disk
                scan_root = _resolve_storage_path(storage, owner_root)
                if scan_root.exists():
                    for f in scan_root.glob("*.json"):
                        sid = f.stem
                        if (owner_key, sid) not in _sessions:
                            sessions_info.append({
                                "session_id": sid,
                                "initialized": False,
                                "storage_path": str(scan_root),
                                "saved": True,
                            })
                return ToolResult(success=True, output=json.dumps(sessions_info, indent=2))

            elif action == "save":
                session_id = _validate_session_id(session_id)
                owner_key, _ = _browser_owner()
                session_key = (owner_key, session_id)
                if session_key in _sessions:
                    _sessions[session_key].save_state()
                    return ToolResult(success=True, output=f"Saved session: {session_id}")
                return ToolResult(success=False, output="", error=f"Session not found: {session_id}")

            elif action == "load":
                session = get_or_create_session(session_id, storage_path=storage, headless=self.headless, timeout=self.timeout)
                session.initialize()
                loaded = session.load_state()
                return ToolResult(success=True, output=f"Loaded session: {session_id} (state restored: {loaded})")

            elif action == "close":
                session_id = _validate_session_id(session_id)
                owner_key, _ = _browser_owner()
                session_key = (owner_key, session_id)
                if session_key in _sessions:
                    _sessions[session_key].close()
                    del _sessions[session_key]
                    return ToolResult(success=True, output=f"Closed session: {session_id}")
                return ToolResult(success=False, output="", error=f"Session not found: {session_id}")

            elif action == "close_all":
                close_all_sessions()
                return ToolResult(success=True, output="Closed all sessions")

        except Exception as exc:
            return ToolResult(
                success=False,
                output="",
                error=f"Browser session failed: {exc}",
            )


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    "BrowserNavigateTool",
    "BrowserClickTool",
    "BrowserTypeTool",
    "BrowserScreenshotTool",
    "BrowserExtractTool",
    "BrowserScrollTool",
    "BrowserBackTool",
    "BrowserForwardTool",
    "BrowserPressTool",
    "BrowserGetImagesTool",
    "BrowserVisionTool",
    "BrowserConsoleTool",
    "BrowserCDPTool",
    "BrowserDialogTool",
    "BrowserExecTool",
    "BrowserVaultTool",
    "BrowserSessionTool",
    "BrowserSession",
    "browser_execution_context",
    "get_or_create_session",
    "close_session",
    "close_all_sessions",
]