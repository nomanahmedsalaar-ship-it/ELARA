"""Tests for the SCOUT cell (bio/scout.py) — autonomous browser research."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from elara.bio.cell import BioCell, CellState
from elara.bio.organelle import Organelle
from elara.bio.scout import (
    BrowserOrganelle,
    ResearchReport,
    ScoutCell,
    WebSearchOrganelle,
    _DDGResultParser,
    _report_to_dict,
    _strip_html,
)


# =========================================================================
# Helpers
# =========================================================================

def _make_cell() -> ScoutCell:
    """Create and activate a ScoutCell."""
    cell = ScoutCell(cell_id="test_scout")
    cell.activate()
    return cell


HTML_SAMPLE = (
    "<html><head><title>Page</title></head>"
    "<body><div class='result class2'>"
    "<a href='https://example.com/1'>Link 1</a>"
    "<h2>First Result</h2>"
    "<p>A short snippet for the first result.</p>"
    "</div>"
    "<div class='result'>"
    "<a href='https://example.com/2'>Link 2</a>"
    "<h2>Second Result</h2>"
    "<p>Another snippet for the second.</p>"
    "</div>"
    "<div class='not-result'>ignored</div>"
    "<div class='result'>"
    "<a href='https://example.com/3'>Link 3</a>"
    "<h2>Third Result</h2>"
    "<p>Yet another snippet here.</p>"
    "</div>"
    "</body></html>"
)


# =========================================================================
# BrowserOrganelle tests
# =========================================================================

class TestBrowserOrganelleProcess:
    """Browser organelle process() dispatches correctly."""

    def test_default_kind(self):
        org = BrowserOrganelle()
        assert org.kind == "browser"

    def test_navigate_with_url(self):
        org = BrowserOrganelle()
        with patch.object(org, "_create_tool", return_value=None):
            with patch.object(org, "_navigate_fallback", return_value={"status": "ok", "url": "https://x.com", "content": "hi"}):
                result = org.process({"action": "navigate", "url": "https://x.com"})
        assert result["status"] == "ok"

    def test_navigate_without_url(self):
        org = BrowserOrganelle()
        result = org.process({"action": "navigate"})
        assert result["status"] == "error"
        assert "URL required" in result["error"]

    def test_extract_action(self):
        org = BrowserOrganelle()
        result = org.process({
            "action": "extract",
            "url": "https://x.com",
            "selector": "body",
        })
        assert result["status"] == "extract_ready"
        assert result["url"] == "https://x.com"

    def test_extract_without_url(self):
        org = BrowserOrganelle()
        result = org.process({"action": "extract"})
        assert result["status"] == "error"
        assert "URL required" in result["error"]

    def test_get_session(self):
        org = BrowserOrganelle()
        result = org.process({"action": "get_session"})
        assert result["status"] == "ok"
        assert "session" in result
        assert result["session"]["cookies"] == []
        assert result["session"]["tabs"] == []

    def test_clear_session(self):
        org = BrowserOrganelle()
        org.cookies.append({"name": "sid", "value": "abc"})
        org.tabs.append({"url": "https://x.com"})
        org.history.append({"url": "https://x.com"})
        result = org.process({"action": "clear_session"})
        assert result["status"] == "session_cleared"
        assert org.cookies == []
        assert org.tabs == []
        assert org.history == []

    def test_unknown_action(self):
        org = BrowserOrganelle()
        result = org.process({"action": "teleport"})
        assert result["status"] == "unknown_action"

    def test_workload_adjusts(self):
        org = BrowserOrganelle(capacity=10.0)
        org.process({"action": "navigate", "url": "https://x.com"})
        assert org.workload > 0

    def test_utilization(self):
        org = BrowserOrganelle(capacity=10.0, workload=2.0)
        assert org.utilization() == pytest.approx(0.2)


# =========================================================================
# Session persistence tests
# =========================================================================

class TestBrowserSessionPersistence:
    """Cookies, tabs, and history persist across process() calls."""

    def test_tabs_persist_across_calls(self):
        org = BrowserOrganelle()
        with patch.object(org, "_create_tool", return_value=None):
            with patch.object(org, "_navigate_fallback", return_value={"status": "ok", "url": "https://a.com", "content": "x"}):
                org.process({"action": "navigate", "url": "https://a.com"})
        assert len(org.tabs) == 1
        assert org.tabs[0]["url"] == "https://a.com"

        with patch.object(org, "_create_tool", return_value=None):
            with patch.object(org, "_navigate_fallback", return_value={"status": "ok", "url": "https://b.com", "content": "y"}):
                org.process({"action": "navigate", "url": "https://b.com"})
        assert len(org.tabs) == 2

    def test_history_persists_across_calls(self):
        org = BrowserOrganelle()
        for url in ["https://a.com", "https://b.com", "https://c.com"]:
            with patch.object(org, "_create_tool", return_value=None):
                with patch.object(org, "_navigate_fallback", return_value={"status": "ok", "url": url, "content": "ok"}):
                    org.process({"action": "navigate", "url": url})
        assert len(org.history) == 3
        urls = [h["url"] for h in org.history]
        assert urls == ["https://a.com", "https://b.com", "https://c.com"]

    def test_max_tabs_enforced(self):
        org = BrowserOrganelle(max_tabs=3)
        for i in range(5):
            with patch.object(org, "_create_tool", return_value=None):
                with patch.object(org, "_navigate_fallback", return_value={"status": "ok", "url": f"https://{i}.com", "content": "x"}):
                    org.process({"action": "navigate", "url": f"https://{i}.com"})
        assert len(org.tabs) == 3
        # First two should be evicted
        assert all(t["url"] != "https://0.com" for t in org.tabs)
        assert all(t["url"] != "https://1.com" for t in org.tabs)

    def test_max_history_enforced(self):
        org = BrowserOrganelle(max_history=3)
        for i in range(5):
            with patch.object(org, "_create_tool", return_value=None):
                with patch.object(org, "_navigate_fallback", return_value={"status": "ok", "url": f"https://{i}.com", "content": "x"}):
                    org.process({"action": "navigate", "url": f"https://{i}.com"})
        assert len(org.history) == 3

    def test_session_snapshot_includes_state(self):
        org = BrowserOrganelle()
        with patch.object(org, "_create_tool", return_value=None):
            with patch.object(org, "_navigate_fallback", return_value={"status": "ok", "url": "https://x.com", "content": "hi"}):
                org.process({"action": "navigate", "url": "https://x.com"})
        snap = org.process({"action": "get_session"})["session"]
        assert len(snap["tabs"]) == 1
        assert len(snap["history"]) == 1

    def test_cleared_session_returns_empty(self):
        org = BrowserOrganelle()
        org.cookies.append({"n": "v"})
        org.process({"action": "clear_session"})
        snap = org.process({"action": "get_session"})["session"]
        assert snap["cookies"] == []
        assert snap["tabs"] == []
        assert snap["history"] == []


# =========================================================================
# WebSearchOrganelle tests
# =========================================================================

class TestWebSearchOrganelleProcess:
    """WebSearchOrganelle process() returns results or errors."""

    def test_default_kind(self):
        org = WebSearchOrganelle()
        assert org.kind == "web_search"

    def test_empty_query_returns_error(self):
        org = WebSearchOrganelle()
        result = org.process({"query": ""})
        assert result["status"] == "error"
        assert "Search query required" in result["error"]

    def test_search_with_mocks(self):
        org = WebSearchOrganelle()
        fake_results = [
            {"url": "https://x.com", "title": "X", "snippet": "Snippet X"},
        ]
        with patch.object(org, "_search_ddg", return_value=fake_results):
            result = org.process({"query": "test"})
        assert result["status"] == "ok"
        assert len(result["results"]) == 1

    def test_workload_adjusts(self):
        org = WebSearchOrganelle(capacity=10.0)
        with patch.object(org, "_search_ddg", return_value=[]):
            org.process({"query": "test"})
        assert org.workload > 0


# =========================================================================
# _DDGResultParser tests
# =========================================================================

class TestDDGResultParser:
    """HTML parser correctly extracts DuckDuckGo search results."""

    def test_parses_multiple_results(self):
        parser = _DDGResultParser(max_results=5)
        parser.feed(HTML_SAMPLE)
        assert len(parser.results) == 3

    def test_first_result(self):
        parser = _DDGResultParser()
        parser.feed(HTML_SAMPLE)
        assert parser.results[0]["url"] == "https://example.com/1"
        assert parser.results[0]["title"] == "First Result"
        assert "first result" in parser.results[0]["snippet"].lower()

    def test_ignores_non_result_divs(self):
        parser = _DDGResultParser()
        parser.feed(HTML_SAMPLE)
        urls = [r["url"] for r in parser.results]
        assert "ignored" not in urls

    def test_respects_max_results(self):
        parser = _DDGResultParser(max_results=1)
        parser.feed(HTML_SAMPLE)
        assert len(parser.results) == 1
        assert parser.results[0]["url"] == "https://example.com/1"

    def test_empty_html(self):
        parser = _DDGResultParser()
        parser.feed("<html><body></body></html>")
        assert parser.results == []


# =========================================================================
# _strip_html tests
# =========================================================================

class TestStripHtml:
    def test_basic_strip(self):
        assert _strip_html("<p>Hello</p>") == "Hello"

    def test_nested_tags(self):
        assert _strip_html("<div><p><strong>Bold</strong> text</p></div>") == "Bold text"

    def test_html_entities(self):
        assert _strip_html("&amp; &lt;") == "& <"

    def test_whitespace_normalization(self):
        result = _strip_html("<p>  hello    world  </p>")
        assert result == "hello world"

    def test_empty_string(self):
        assert _strip_html("") == ""

    def test_no_tags(self):
        assert _strip_html("plain text") == "plain text"


# =========================================================================
# _report_to_dict tests
# =========================================================================

class TestReportToDict:
    def test_round_trip(self):
        report = ResearchReport(
            query="AI",
            sources=["https://x.com"],
            findings=["AI is cool"],
            summary="AI summary",
            step_count=3,
        )
        d = _report_to_dict(report)
        assert d["status"] == "research_complete"
        assert d["query"] == "AI"
        assert d["sources"] == ["https://x.com"]
        assert d["findings"] == ["AI is cool"]
        assert d["summary"] == "AI summary"
        assert d["step_count"] == 3


# =========================================================================
# ScoutCell lifecycle tests
# =========================================================================

class TestScoutCellLifecycle:
    """ScoutCell inherits BioCell lifecycle correctly."""

    def test_default_state_is_birth(self):
        cell = ScoutCell()
        assert cell.state is CellState.BIRTH

    def test_kind_is_scout(self):
        cell = ScoutCell()
        assert cell.kind == "scout"

    def test_activate(self):
        cell = _make_cell()
        assert cell.state is CellState.ACTIVE

    def test_organelles_auto_added(self):
        cell = _make_cell()
        kinds = [o.kind for o in cell.list_organelles()]
        assert "browser" in kinds
        assert "web_search" in kinds

    def test_browser_property(self):
        cell = _make_cell()
        assert isinstance(cell.browser, BrowserOrganelle)

    def test_search_property(self):
        cell = _make_cell()
        assert isinstance(cell.search, WebSearchOrganelle)

    def test_dormancy(self):
        cell = _make_cell()
        cell.dormancy()
        assert cell.state is CellState.DORMANT

    def test_demise(self):
        cell = _make_cell()
        cell.demise()
        assert cell.state is CellState.DECEASED

    def test_custom_id_and_name(self):
        cell = ScoutCell(cell_id="my_scout", name="Recon")
        assert cell.id == "my_scout"
        assert cell.name == "Recon"

    def test_auto_generated_id(self):
        cell = ScoutCell()
        assert cell.id.startswith("scout_")

    def test_pre_configured_organelles(self):
        browser = BrowserOrganelle(name="custom_browser")
        search = WebSearchOrganelle(name="custom_search")
        cell = ScoutCell(browser=browser, search=search)
        assert cell.browser.name == "custom_browser"
        assert cell.search.name == "custom_search"


# =========================================================================
# ScoutCell research workflow tests
# =========================================================================

class TestScoutCellResearch:
    """Full research workflow with mocked search and navigation."""

    def _mock_search(self, org: WebSearchOrganelle) -> MagicMock:
        return patch.object(
            org,
            "_search_ddg",
            return_value=[
                {"url": "https://example.com/1", "title": "Title 1", "snippet": "Snippet 1"},
                {"url": "https://example.com/2", "title": "Title 2", "snippet": "Snippet 2"},
            ],
        )

    def _mock_navigate(self, org: BrowserOrganelle) -> MagicMock:
        return patch.object(
            org,
            "_navigate_fallback",
            return_value={"status": "ok", "url": "https://example.com/1", "content": "<p>Page content here</p>"},
        )

    def test_research_returns_report(self):
        cell = _make_cell()
        with self._mock_search(cell.search):
            with self._mock_navigate(cell.browser):
                report = cell.research("quantum computing")
        assert isinstance(report, ResearchReport)
        assert report.query == "quantum computing"
        assert report.step_count > 0
        assert report.sources
        assert report.findings
        assert report.summary

    def test_research_aborts_on_search_failure(self):
        cell = _make_cell()
        with patch.object(cell.search, "_search_ddg", side_effect=Exception("network")):
            report = cell.research("x")
        assert report.sources == []
        assert "Search failed" in report.findings[0]

    def test_research_no_results(self):
        cell = _make_cell()
        with patch.object(cell.search, "_search_ddg", return_value=[]):
            report = cell.research("x")
        assert report.sources == []
        assert "No search results" in report.findings[0]

    def test_research_max_results(self):
        cell = _make_cell()
        with self._mock_search(cell.search):
            with self._mock_navigate(cell.browser):
                report = cell.research("test", max_results=1)
        assert len(report.sources) <= 1

    def test_search_and_summarize_returns_report(self):
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[
                {"url": "https://a.com", "title": "A", "snippet": "Snippet A"},
            ],
        ):
            report = cell.search_and_summarize("test")
        assert isinstance(report, ResearchReport)
        assert report.query == "test"
        assert len(report.sources) == 1

    def test_search_and_summarize_aborts_on_failure(self):
        cell = _make_cell()
        with patch.object(cell.search, "_search_ddg", side_effect=Exception("timeout")):
            report = cell.search_and_summarize("x")
        assert report.sources == []
        assert report.summary == "Research aborted."

    def test_process_message_research_action(self):
        cell = _make_cell()
        with self._mock_search(cell.search):
            with self._mock_navigate(cell.browser):
                results = cell.process_message({"action": "research", "query": "AI"})
        assert len(results) == 1
        assert results[0]["status"] == "research_complete"
        assert results[0]["query"] == "AI"

    def test_process_message_search_and_summarize_action(self):
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[{"url": "https://x.com", "title": "X", "snippet": "S"}],
        ):
            results = cell.process_message({"action": "search_and_summarize", "query": "ML"})
        assert len(results) == 1
        assert results[0]["status"] == "research_complete"

    def test_process_message_delegates_other_actions(self):
        cell = _make_cell()
        # Actions that are not research/search_and_summarize go to parent BioCell
        results = cell.process_message({"action": "write", "key": "k", "value": 1})
        # No matching organelles for "write" action, so empty list
        assert isinstance(results, list)


# =========================================================================
# Multi-step research autonomy tests
# =========================================================================

class TestMultiStepResearchAutonomy:
    """ScoutCell runs multi-step research autonomously."""

    def test_step_count_increments(self):
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[
                {"url": "https://a.com", "title": "A", "snippet": "A snippet"},
                {"url": "https://b.com", "title": "B", "snippet": "B snippet"},
                {"url": "https://c.com", "title": "C", "snippet": "C snippet"},
            ],
        ):
            with patch.object(
                cell.browser,
                "_navigate_fallback",
                return_value={"status": "ok", "url": "https://a.com", "content": "<p>Content A</p>"},
            ):
                report = cell.research("multi step", max_results=3)
        # 1 search step + 3 navigate steps = 4
        assert report.step_count == 4

    def test_findings_include_titles(self):
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[
                {"url": "https://a.com", "title": "Unique Title", "snippet": "S"},
            ],
        ):
            with patch.object(
                cell.browser,
                "_navigate_fallback",
                return_value={"status": "ok", "url": "https://a.com", "content": "<p>Text</p>"},
            ):
                report = cell.research("q")
        assert any("Unique Title" in f for f in report.findings)

    def test_sources_populated(self):
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[
                {"url": "https://a.com", "title": "A", "snippet": "S"},
                {"url": "https://b.com", "title": "B", "snippet": "S"},
            ],
        ):
            with patch.object(
                cell.browser,
                "_navigate_fallback",
                return_value={"status": "ok", "url": "https://a.com", "content": "ok"},
            ):
                report = cell.research("q", max_results=2)
        assert len(report.sources) == 2

    def test_session_persists_through_research(self):
        """Tabs and history accumulate as research visits pages."""
        cell = _make_cell()
        initial_tab_count = len(cell.browser.tabs)
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[
                {"url": "https://a.com", "title": "A", "snippet": "S"},
                {"url": "https://b.com", "title": "B", "snippet": "S"},
            ],
        ):
            with patch.object(
                cell.browser,
                "_create_tool",
                return_value=None,
            ):
                with patch.object(
                    cell.browser,
                    "_navigate_fallback",
                    return_value={"status": "ok", "url": "https://a.com", "content": "ok"},
                ):
                    cell.research("persistence", max_results=2)
        assert len(cell.browser.tabs) == initial_tab_count + 2

    def test_summary_references_query(self):
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[
                {"url": "https://a.com", "title": "A", "snippet": "S"},
            ],
        ):
            with patch.object(
                cell.browser,
                "_create_tool",
                return_value=None,
            ):
                with patch.object(
                    cell.browser,
                    "_navigate_fallback",
                    return_value={"status": "ok", "url": "https://a.com", "content": "<p>Text</p>"},
                ):
                    report = cell.research("my specific query")
        assert "my specific query" in report.summary

    def test_research_fallback_to_snippet_when_no_content(self):
        """When navigation returns no content, fall back to search snippet."""
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[
                {"url": "https://a.com", "title": "Title", "snippet": "Fallback snippet"},
            ],
        ):
            with patch.object(
                cell.browser,
                "_create_tool",
                return_value=None,
            ):
                with patch.object(
                    cell.browser,
                    "_navigate_fallback",
                    return_value={"status": "ok", "url": "https://a.com", "content": ""},
                ):
                    report = cell.research("q")
        assert any("Fallback snippet" in f for f in report.findings)

    def test_clear_session_between_research_runs(self):
        """clear_session() wipes state so the next research starts fresh."""
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[{"url": "https://a.com", "title": "A", "snippet": "S"}],
        ):
            with patch.object(
                cell.browser,
                "_create_tool",
                return_value=None,
            ):
                with patch.object(
                    cell.browser,
                    "_navigate_fallback",
                    return_value={"status": "ok", "url": "https://a.com", "content": "ok"},
                ):
                    cell.research("first")
        assert len(cell.browser.tabs) >= 1
        cell.clear_session()
        assert len(cell.browser.tabs) == 0
        assert len(cell.browser.history) == 0


# =========================================================================
# Error handling tests
# =========================================================================

class TestErrorHandling:
    """ScoutCell handles errors gracefully."""

    def test_navigate_fallback_on_exception(self):
        org = BrowserOrganelle()
        with patch.object(org, "_create_tool", return_value=None):
            with patch("elara.bio.scout.urllib.request.urlopen", side_effect=Exception("connection refused")):
                result = org.process({"action": "navigate", "url": "https://bad.com"})
        assert result["status"] == "error"
        assert "connection refused" in result["error"]

    def test_search_organelle_exception(self):
        org = WebSearchOrganelle()
        with patch.object(org, "_search_ddg", side_effect=ConnectionError("timeout")):
            result = org.process({"query": "test"})
        assert result["status"] == "error"
        assert "timeout" in result["error"]
        assert result["results"] == []

    def test_research_handles_missing_url_in_results(self):
        """Results with empty URLs are skipped without crashing."""
        cell = _make_cell()
        with patch.object(
            cell.search,
            "_search_ddg",
            return_value=[
                {"url": "", "title": "Empty URL", "snippet": "No URL"},
                {"url": "https://ok.com", "title": "OK", "snippet": "Good"},
            ],
        ):
            with patch.object(
                cell.browser,
                "_navigate_fallback",
                return_value={"status": "ok", "url": "https://ok.com", "content": "ok"},
            ):
                report = cell.research("missing urls")
        assert isinstance(report, ResearchReport)
        assert "" not in report.sources

    def test_process_message_on_deceased_cell_raises(self):
        cell = ScoutCell(cell_id="dead_scout")
        cell.activate()
        cell.demise()
        with pytest.raises(RuntimeError, match="deceased"):
            cell.process_message({"action": "research", "query": "x"})

    def test_browser_organelle_workload_floor(self):
        """Workload never goes negative."""
        org = BrowserOrganelle(workload=0.0)
        org._adjust_workload(-10.0)
        assert org.workload == 0.0

    def test_ddg_parser_malformed_html(self):
        """Parser doesn't crash on malformed HTML."""
        parser = _DDGResultParser()
        parser.feed("<div class='result'><a href='https://x.com'><h2>Unclosed")
        assert isinstance(parser.results, list)

    def test_strip_html_preserves_text(self):
        assert _strip_html("<p>Keep this</p>") == "Keep this"


# =========================================================================
# ScoutCell integration with BioCell
# =========================================================================

class TestScoutCellBioCellIntegration:
    """ScoutCell integrates with the BioCell system."""

    def test_is_instance_of_bio_cell(self):
        cell = ScoutCell()
        assert isinstance(cell, BioCell)

    def test_health_works(self):
        cell = _make_cell()
        health = cell.health()
        assert 0 <= health <= 100

    def test_find_organelle(self):
        cell = _make_cell()
        browser = cell.find_organelle("browser")
        assert len(browser) == 1
        search = cell.find_organelle("web_search")
        assert len(search) == 1

    def test_process_message_routes_to_organelles(self):
        """Non-research actions fall through to BioCell organelle routing."""
        cell = _make_cell()
        # BrowserOrganelle handles "navigate"
        with patch.object(
            cell.browser,
            "_navigate_fallback",
            return_value={"status": "ok", "url": "https://test.com", "content": "hi"},
        ):
            results = cell.process_message(
                {"action": "navigate", "url": "https://test.com"},
                organelle_kind="browser",
            )
        assert len(results) == 1

    def test_add_extra_organelle(self):
        cell = _make_cell()
        extra = Organelle(name="extra", kind="scanner")
        cell.add_organelle(extra)
        assert len(cell.find_organelle("scanner")) == 1

    def test_cell_metadata(self):
        cell = ScoutCell(metadata={"region": "us-east"})
        assert cell.metadata["region"] == "us-east"
