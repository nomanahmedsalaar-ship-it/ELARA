import json
from unittest.mock import patch, MagicMock

import pytest

from elara.tools.safety_policy import ToolSafetyPolicy
from elara.tools.schema import ToolSchema, ToolParameter
from elara.tools.web_extract import WebExtractTool, _strip_markup
from elara.tools.web_search import WebSearchTool


# ── WebSearchTool ──────────────────────────────────────────────────────


class TestWebSearchToolSchema:
    def test_name_and_description(self):
        tool = WebSearchTool()
        schema = tool.schema
        assert schema.name == "web_search"
        assert "search" in schema.description.lower()

    def test_schema_has_query_parameter(self):
        tool = WebSearchTool()
        schema = tool.schema
        names = [p.name for p in schema.parameters]
        assert "query" in names

    def test_schema_query_required(self):
        tool = WebSearchTool()
        param = next(p for p in tool.schema.parameters if p.name == "query")
        assert param.required is True
        assert param.type == "string"

    def test_schema_has_optional_limit(self):
        tool = WebSearchTool()
        param = next(
            (p for p in tool.schema.parameters if p.name == "limit"), None
        )
        assert param is not None
        assert param.type == "integer"
        assert param.required is False


class TestWebSearchToolExecute:
    def test_empty_query_returns_error(self):
        tool = WebSearchTool()
        result = tool.execute(query="")
        assert result.success is False
        assert "empty" in result.error.lower() or result.error

    def test_schema_validation_rejects_missing_query(self):
        tool = WebSearchTool()
        schema = tool.schema
        errors = schema.validate({})
        assert any("query" in e for e in errors)

    def test_schema_validation_accepts_valid_args(self):
        tool = WebSearchTool()
        schema = tool.schema
        errors = schema.validate({"query": "python"})
        assert errors == []

    def test_execute_calls_api_and_parses_results(self):
        tool = WebSearchTool()
        fake_response = {
            "Abstract": "Python is a programming language.",
            "AbstractURL": "https://example.com/python",
            "AbstractSource": "Wikipedia",
            "RelatedTopics": [
                {
                    "Text": "Python 3 is the latest version.",
                    "FirstURL": "https://example.com/py3",
                },
                {
                    "Text": "Python is used for AI.",
                    "FirstURL": "https://example.com/ai",
                },
            ],
        }

        mock_resp = MagicMock()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_resp.read.return_value = json.dumps(fake_response).encode()
        mock_resp.headers.get.return_value = "application/json; charset=utf-8"

        with patch("elara.tools.web_search.urllib.request.urlopen",
                   return_value=mock_resp):
            result = tool.execute(query="python", limit=5)

        assert result.success is True
        output = json.loads(result.output)
        assert output["query"] == "python"
        assert len(output["results"]) >= 1
        assert output["results"][0]["description"] == "Python is a programming language."

    def test_execute_respects_limit(self):
        tool = WebSearchTool()
        fake_response = {
            "Abstract": "",
            "AbstractURL": "",
            "AbstractSource": "",
            "RelatedTopics": [
                {"Text": f"Result {i}", "FirstURL": f"https://example.com/{i}"}
                for i in range(20)
            ],
        }

        mock_resp = MagicMock()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_resp.read.return_value = json.dumps(fake_response).encode()
        mock_resp.headers.get.return_value = "application/json"

        with patch("elara.tools.web_search.urllib.request.urlopen",
                   return_value=mock_resp):
            result = tool.execute(query="x", limit=3)

        assert result.success is True
        output = json.loads(result.output)
        assert len(output["results"]) == 3

    def test_execute_returns_no_results_gracefully(self):
        tool = WebSearchTool()
        fake_response = {"Abstract": "", "RelatedTopics": []}

        mock_resp = MagicMock()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_resp.read.return_value = json.dumps(fake_response).encode()
        mock_resp.headers.get.return_value = "application/json"

        with patch("elara.tools.web_search.urllib.request.urlopen",
                   return_value=mock_resp):
            result = tool.execute(query="zzzz_no_results_xyz")

        assert result.success is True
        output = json.loads(result.output)
        assert output["results"] == []

    def test_network_error_returns_failure(self):
        tool = WebSearchTool()
        with patch("elara.tools.web_search.urllib.request.urlopen",
                   side_effect=RuntimeError("DNS failure")), \
             patch("elara.tools.web_search.subprocess.run",
                   side_effect=RuntimeError("curl unavailable")):
            result = tool.execute(query="test")
        assert result.success is False
        assert result.error is not None


# ── WebExtractTool ──────────────────────────────────────────────────────


class TestWebExtractToolSchema:
    def test_name_and_description(self):
        tool = WebExtractTool()
        schema = tool.schema
        assert schema.name == "web_extract"
        assert "stripped" in schema.description.lower()

    def test_schema_has_url_parameter(self):
        tool = WebExtractTool()
        names = [p.name for p in tool.schema.parameters]
        assert "url" in names

    def test_url_is_required(self):
        tool = WebExtractTool()
        param = next(p for p in tool.schema.parameters if p.name == "url")
        assert param.required is True
        assert param.type == "string"

    def test_schema_validation_rejects_empty_url(self):
        tool = WebExtractTool()
        errors = tool.schema.validate({})
        assert any("url" in e for e in errors)

    def test_schema_validation_accepts_valid_url(self):
        tool = WebExtractTool()
        errors = tool.schema.validate({"url": "https://example.com"})
        assert errors == []


class TestWebExtractToolExecute:
    def test_empty_url_returns_error(self):
        tool = WebExtractTool()
        result = tool.execute(url="")
        assert result.success is False

    def test_fetch_and_strip_returns_text(self):
        tool = WebExtractTool()
        html = (
            "<html><head><title>Hello</title></head>"
            "<body><h1>World</h1><p>Some content.</p></body></html>"
        )

        mock_resp = MagicMock()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_resp.read.return_value = html.encode("utf-8")
        mock_resp.headers.get.return_value = "text/html; charset=utf-8"

        with patch("elara.tools.web_extract.urllib.request.urlopen",
                   return_value=mock_resp):
            result = tool.execute(url="https://example.com")

        assert result.success is True
        assert "Hello" in result.output
        assert "World" in result.output
        assert "Some content" in result.output
        assert "<" not in result.output

    def test_script_tags_removed(self):
        tool = WebExtractTool()
        html = (
            "<html><body>"
            "<script>alert('bad');</script>"
            "<p>Safe content</p>"
            "</body></html>"
        )

        mock_resp = MagicMock()
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)
        mock_resp.read.return_value = html.encode("utf-8")
        mock_resp.headers.get.return_value = "text/html"

        with patch("elara.tools.web_extract.urllib.request.urlopen",
                   return_value=mock_resp):
            result = tool.execute(url="https://example.com")

        assert result.success is True
        assert "alert" not in result.output
        assert "Safe content" in result.output

    def test_http_error_returns_failure(self):
        tool = WebExtractTool()
        with patch(
            "elara.tools.web_extract.urllib.request.urlopen",
            side_effect=ConnectionError("connection refused"),
        ):
            result = tool.execute(url="https://example.com")
        assert result.success is False
        assert result.error is not None


# ── _strip_markup helper ───────────────────────────────────────────────


class TestStripMarkup:
    def test_removes_simple_tags(self):
        assert _strip_markup("<p>Hello</p>") == "Hello"

    def test_removes_nested_tags(self):
        raw = "<div><span>text</span></div>"
        assert _strip_markup(raw) == "text"

    def test_removes_script_block(self):
        raw = "<p>Before</p><script>evil()</script><p>After</p>"
        out = _strip_markup(raw)
        assert "evil" not in out
        assert "Before" in out
        assert "After" in out

    def test_collapses_whitespace(self):
        raw = "<p>Hello    World</p>"
        out = _strip_markup(raw)
        assert "  " not in out

    def test_empty_string(self):
        assert _strip_markup("") == ""

    def test_no_tags(self):
        assert _strip_markup("plain text") == "plain text"


# ── Safety policy ──────────────────────────────────────────────────────


class TestSafetyPolicyWebTools:
    def test_web_search_allowed_without_approval(self):
        policy = ToolSafetyPolicy()
        tool = WebSearchTool()
        allowed, error = policy.validate(tool, {"query": "test"})
        assert allowed is True
        assert error is None

    def test_web_extract_allowed_without_approval(self):
        policy = ToolSafetyPolicy()
        tool = WebExtractTool()
        allowed, error = policy.validate(tool, {"url": "https://example.com"})
        assert allowed is True
        assert error is None
