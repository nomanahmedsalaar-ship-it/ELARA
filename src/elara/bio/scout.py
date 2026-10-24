"""SCOUT cell — autonomous browser research for the ELARA colony.

Components
----------
BrowserOrganelle
    Wraps ``elara.tools.browser`` tools and provides session-level state
    (cookies, tabs, history) that persists across ``process()`` calls.
WebSearchOrganelle
    Pure-stdlib web search via DuckDuckGo HTML endpoint.
ResearchReport
    Typed output produced by the research workflow.
ScoutCell
    BioCell subclass (kind="scout") pre-wired with browser and search
    organelles; exposes high-level ``research()`` and ``search_and_summarize()``.
"""

from __future__ import annotations

import html
import re
import uuid
import urllib.request
import urllib.parse
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from elara.bio.cell import BioCell, CellState
from elara.bio.organelle import Organelle


# ---- Typed output ----

@dataclass
class ResearchReport:
    """Structured output of a completed research workflow."""

    query: str
    sources: list[str]
    findings: list[str]
    summary: str
    step_count: int = 0


# ---- Organelles ----

@dataclass
class BrowserOrganelle(Organelle):
    """Wraps elara.tools.browser with session-level state.

    Keeps cookies, open tabs, and navigation history that persist across
    multiple ``process()`` calls within the same cell lifecycle.
    """

    kind: str = "browser"

    cookies: list[dict] = field(default_factory=list)
    tabs: list[dict] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    max_tabs: int = 20
    max_history: int = 50
    _tools: dict[str, Any] = field(default_factory=dict, repr=False)

    # ---- public process interface ----

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Handle a browser action and return a result dict."""
        action = payload.get("action", "navigate")
        self._adjust_workload(0.15)

        if action == "navigate":
            return self._navigate(payload)
        if action == "extract":
            return self._extract(payload)
        if action == "get_session":
            return {"status": "ok", "session": self._session_snapshot()}
        if action == "clear_session":
            self.cookies.clear()
            self.tabs.clear()
            self.history.clear()
            return {"status": "session_cleared"}
        return {"status": "unknown_action", "action": action}

    # ---- tool lifecycle ----

    def _create_tool(self, tool_name: str) -> Any | None:
        """Lazily create (and cache) a browser tool by name."""
        if tool_name in self._tools:
            return self._tools[tool_name]
        try:
            from elara.tools.browser import (
                BrowserClickTool,
                BrowserExtractTool,
                BrowserNavigateTool,
                BrowserScreenshotTool,
                BrowserTypeTool,
            )
            _CLS: dict[str, type] = {
                "navigate": BrowserNavigateTool,
                "click": BrowserClickTool,
                "type": BrowserTypeTool,
                "screenshot": BrowserScreenshotTool,
                "extract": BrowserExtractTool,
            }
            self._tools[tool_name] = _CLS[tool_name]()
        except (ImportError, KeyError):
            pass
        return self._tools.get(tool_name)

    # ---- action handlers ----

    def _navigate(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = payload.get("url", "")
        if not url.strip():
            return {"status": "error", "error": "URL required"}

        tool = self._create_tool("navigate")
        if tool is not None:
            result = tool.execute(url=url)
            result_dict = {
                "status": "ok" if result.success else "error",
                "url": url,
                "content": result.output if result.success else "",
                "error": result.error or None,
            }
        else:
            # Fallback to stdlib when browser tools are unavailable
            result_dict = self._navigate_fallback(url)
        if result_dict.get("status") == "ok":
            self._record_visit(url)
        return result_dict

    def _navigate_fallback(self, url: str) -> dict[str, Any]:
        """Use urllib when playwright/browser tools are not installed."""
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "ELARA/Scout/1.0"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                content = resp.read().decode("utf-8", errors="replace")
            return {"status": "ok", "url": url, "content": content[:50000]}
        except Exception as exc:
            return {"status": "error", "error": str(exc)}

    def _extract(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = payload.get("url", "")
        selector = payload.get("selector", "body")
        if not url.strip():
            return {"status": "error", "error": "URL required for extraction"}
        return {
            "status": "extract_ready",
            "url": url,
            "selector": selector,
        }

    # ---- session helpers ----

    def _record_visit(self, url: str) -> None:
        self.tabs.append({"url": url})
        if len(self.tabs) > self.max_tabs:
            self.tabs.pop(0)
        self.history.append({"url": url})
        if len(self.history) > self.max_history:
            self.history.pop(0)

    def _session_snapshot(self) -> dict[str, Any]:
        return {
            "cookies": list(self.cookies),
            "tabs": list(self.tabs),
            "history": list(self.history),
        }


@dataclass
class WebSearchOrganelle(Organelle):
    """Pure-stdlib web search via DuckDuckGo HTML endpoint."""

    kind: str = "web_search"

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Execute a web search and return results."""
        self._adjust_workload(0.2)
        query = payload.get("query", "")
        max_results = payload.get("max_results", 5)
        if not query.strip():
            return {"status": "error", "error": "Search query required"}
        try:
            results = self._search_ddg(query, max_results)
            return {"status": "ok", "results": results}
        except Exception as exc:
            return {"status": "error", "error": str(exc), "results": []}

    def _search_ddg(self, query: str, max_results: int) -> list[dict]:
        encoded = urllib.parse.urlencode({"q": query})
        url = f"https://html.duckduckgo.com/html/?{encoded}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (ELARA Scout)"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        parser = _DDGResultParser(max_results)
        parser.feed(body)
        return parser.results


# ---- DuckDuckGo HTML parser ----

class _DDGResultParser(HTMLParser):
    """Minimal parser for DuckDuckGo HTML search results.

    Extracts ``<a href>``, ``<h2>`` (title), and ``<p>`` (snippet)
    from ``<div class="result ...">`` containers.
    """

    def __init__(self, max_results: int = 5) -> None:
        super().__init__()
        self.max_results = max_results
        self.results: list[dict] = []
        self._in_result = False
        self._current: dict[str, str] = {}
        self._in_h2 = False
        self._in_p = False
        self._text_buf: list[str] = []

    # -- HTMLParser overrides --

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        ad = {k: v for k, v in attrs if k}
        cls = ad.get("class") or ""
        if tag == "div" and "result" in cls:
            self._in_result = True
            self._current = {}
        if self._in_result and len(self.results) < self.max_results:
            href = ad.get("href")
            if tag == "a" and href and "url" not in self._current:
                self._current["url"] = href
            if tag == "h2":
                self._in_h2 = True
                self._text_buf = []
            if tag == "p":
                self._in_p = True
                self._text_buf = []

    def handle_endtag(self, tag: str) -> None:
        if self._in_h2 and tag == "h2":
            self._current["title"] = "".join(self._text_buf).strip()
            self._in_h2 = False
            self._text_buf = []
        if self._in_p and tag == "p":
            self._current["snippet"] = "".join(self._text_buf).strip()
            self._in_p = False
            self._text_buf = []
        if tag == "div" and self._in_result:
            if self._current:
                self.results.append(dict(self._current))
            self._in_result = False
            self._current = {}

    def handle_data(self, data: str) -> None:
        if self._in_h2 or self._in_p:
            self._text_buf.append(data)


# ---- ScoutCell ----

class ScoutCell(BioCell):
    """SCOUT cell for autonomous browser research.

    Extends BioCell with pre-configured browser and web-search organelles,
    session persistence, and a multi-step research workflow.

    Parameters
    ----------
    cell_id :
        Unique cell identifier. Auto-generated if not provided.
    name :
        Display name for the cell.
    browser :
        Pre-configured BrowserOrganelle (created if None).
    search :
        Pre-configured WebSearchOrganelle (created if None).
    metadata :
        Arbitrary metadata attached to the cell.
    """

    def __init__(
        self,
        cell_id: str | None = None,
        name: str = "scout",
        browser: BrowserOrganelle | None = None,
        search: WebSearchOrganelle | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            id=cell_id or f"scout_{uuid.uuid4().hex[:8]}",
            name=name,
            kind="scout",
            metadata=metadata or {},
        )
        self._browser_organelle: BrowserOrganelle = browser or BrowserOrganelle()
        self._search_organelle: WebSearchOrganelle = (
            search or WebSearchOrganelle()
        )
        self.add_organelle(self._browser_organelle)
        self.add_organelle(self._search_organelle)

    @property
    def browser(self) -> BrowserOrganelle:
        """The browser organelle."""
        return self._browser_organelle

    @property
    def search(self) -> WebSearchOrganelle:
        """The web-search organelle."""
        return self._search_organelle

    # ---- research workflow ----

    def research(self, query: str, max_results: int = 3) -> ResearchReport:
        """Full research workflow: search -> visit -> extract -> summarize.

        Steps
        -----
        1. Search the web for *query* (via WebSearchOrganelle).
        2. Navigate to each result URL and extract text (via BrowserOrganelle).
        3. Build a concise summary from the findings.
        4. Return a typed ``ResearchReport``.
        """
        sources: list[str] = []
        findings: list[str] = []
        step_count = 0

        # Step 1: search
        search_result = self._search_organelle.process({
            "query": query,
            "max_results": max_results,
        })
        step_count += 1

        if search_result.get("status") != "ok":
            return ResearchReport(
                query=query,
                sources=[],
                findings=[f"Search failed: {search_result.get('error', 'unknown')}"],
                summary="Research aborted: search failed.",
                step_count=step_count,
            )

        search_results = search_result.get("results", [])
        if not search_results:
            return ResearchReport(
                query=query,
                sources=[],
                findings=["No search results found."],
                summary=f"No results for '{query}'.",
                step_count=step_count,
            )

        # Step 2: visit + extract top results
        for result in search_results[:max_results]:
            url = result.get("url", "")
            if not url:
                continue
            sources.append(url)
            nav_result = self._browser_organelle.process({
                "action": "navigate",
                "url": url,
            })
            step_count += 1

            content = nav_result.get("content", "")
            text = _strip_html(content)
            title = result.get("title", url)
            if text:
                findings.append(f"[{title}] {text[:500]}")
            else:
                snippet = result.get("snippet", "")
                findings.append(f"[{title}] {snippet}")

        # Step 3: summarize
        summary = self._summarize(query, findings)
        return ResearchReport(
            query=query,
            sources=sources,
            findings=findings,
            summary=summary,
            step_count=step_count,
        )

    def search_and_summarize(self, query: str) -> ResearchReport:
        """Convenience: search + summarize without visiting pages.

        Faster than ``research()`` because it skips the navigation step.
        """
        step_count = 0
        search_result = self._search_organelle.process({
            "query": query,
            "max_results": 5,
        })
        step_count += 1

        if search_result.get("status") != "ok":
            return ResearchReport(
                query=query,
                sources=[],
                findings=[f"Search failed: {search_result.get('error')}"],
                summary="Research aborted.",
                step_count=step_count,
            )

        search_results = search_result.get("results", [])
        sources = [r.get("url", "") for r in search_results]
        findings = [
            f"[{r.get('title', '')}] {r.get('snippet', '')}"
            for r in search_results
        ]
        summary = self._summarize(query, findings)
        return ResearchReport(
            query=query,
            sources=sources,
            findings=findings,
            summary=summary,
            step_count=step_count,
        )

    # ---- session management ----

    def get_session(self) -> dict[str, Any]:
        """Return the current browser session snapshot."""
        return self._browser_organelle.process({"action": "get_session"})

    def clear_session(self) -> None:
        """Clear all browser session state (cookies, tabs, history)."""
        self._browser_organelle.process({"action": "clear_session"})

    # ---- internal ----

    def _summarize(self, query: str, findings: list[str]) -> str:
        """Simple text-based summary builder (no LLM required)."""
        if not findings:
            return f"No findings for '{query}'."
        top = findings[:3]
        return f"Research on '{query}': " + "; ".join(t[:200] for t in top)

    def process_message(
        self,
        payload: dict[str, Any],
        organelle_kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Route research actions; delegate everything else to parent."""
        action = payload.get("action", "")
        if action == "research":
            if self._state is CellState.DECEASED:
                raise RuntimeError("Cannot process messages on a deceased cell")
            query = payload.get("query", "")
            max_results = payload.get("max_results", 3)
            report = self.research(query, max_results)
            return [_report_to_dict(report)]
        if action == "search_and_summarize":
            if self._state is CellState.DECEASED:
                raise RuntimeError("Cannot process messages on a deceased cell")
            query = payload.get("query", "")
            report = self.search_and_summarize(query)
            return [_report_to_dict(report)]
        return super().process_message(payload, organelle_kind)


# ---- helpers ----

def _strip_html(text: str) -> str:
    """Remove HTML tags, keeping plain text."""
    clean = re.sub(r"<[^>]+>", " ", text)
    clean = html.unescape(clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def _report_to_dict(report: ResearchReport) -> dict[str, Any]:
    """Convert a ResearchReport to a plain dict for message routing."""
    return {
        "status": "research_complete",
        "query": report.query,
        "sources": report.sources,
        "findings": report.findings,
        "summary": report.summary,
        "step_count": report.step_count,
    }
