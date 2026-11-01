import re
import urllib.error
import urllib.request
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema

# Simple tag stripper — avoids adding a heavyweight dependency.
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t]+")


def _fetch(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (compatible; ELARA/1.0; +https://elara.ai)"
            )
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            # Try to detect charset from Content-Type header
            content_type = resp.headers.get("Content-Type", "")
            charset = "utf-8"
            if "charset=" in content_type:
                charset = content_type.split("charset=")[-1].strip().split(";")[0]
            return raw.decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.reason}") from exc
    except Exception as exc:
        raise RuntimeError(f"Fetch failed: {exc}") from exc


def _strip_markup(html: str) -> str:
    """Remove script/style blocks, tags, and collapse whitespace."""
    # Remove script and style content first
    html = re.sub(r"<(script|style)[^>]*>.*?</(?:script|style)>",
                  "", html, flags=re.DOTALL | re.IGNORECASE)
    text = _TAG_RE.sub(" ", html)
    text = _WS_RE.sub(" ", text)
    # Collapse multiple blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class WebExtractTool(Tool):
    name = "web_extract"
    description = "Fetch a URL and return its content as plain text with markup stripped."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="url",
                    type="string",
                    description="URL to fetch and extract content from.",
                    required=True,
                ),
            ),
        )

    def execute(self, url: str = "", **arguments: Any) -> ToolResult:
        if not url.strip():
            return ToolResult(
                success=False,
                output="",
                error="URL cannot be empty",
            )

        try:
            raw_html = _fetch(url)
        except RuntimeError as exc:
            return ToolResult(success=False, output="", error=str(exc))

        text = _strip_markup(raw_html)

        if not text:
            return ToolResult(
                success=True,
                output="",
                error="Page returned no extractable text content",
            )

        return ToolResult(success=True, output=text)
