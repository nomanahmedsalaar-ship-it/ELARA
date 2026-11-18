import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


def _request_json(url: str, timeout: int = 15) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except Exception as exc:
        raise RuntimeError(f"Web search request failed: {exc}") from exc


# DuckDuckGo Instant Answer API is free, no key required.
_DDG_API = (
    "https://api.duckduckgo.com/?q={query}&format=json&no_html=1"
)


class WebSearchTool(Tool):
    name = "web_search"
    description = "Search the web for information using DuckDuckGo Instant Answer API."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="query",
                    type="string",
                    description="Search query string.",
                    required=True,
                ),
                ToolParameter(
                    name="limit",
                    type="integer",
                    description="Maximum number of results to return (default 5).",
                    required=False,
                ),
            ),
        )

    def execute(
        self, query: str = "", limit: int = 5, **arguments: Any
    ) -> ToolResult:
        if not query.strip():
            return ToolResult(
                success=False,
                output="",
                error="Query cannot be empty",
            )

        limit = max(1, min(int(limit), 20))

        try:
            encoded_query = urllib.parse.quote(query, safe="")
            raw = _request_json(_DDG_API.format(query=encoded_query))
        except RuntimeError as exc:
            # Fallback: use ddgr or similar CLI if the API is unreachable.
            fallback = self._curl_fallback(query, limit)
            if fallback is not None:
                return fallback
            return ToolResult(success=False, output="", error=str(exc))

        results: list[dict[str, str]] = []

        # Primary results from the Instant Answer
        abstract = raw.get("Abstract")
        abstract_url = raw.get("AbstractURL", "")
        abstract_source = raw.get("AbstractSource", "")
        if abstract:
            results.append(
                {
                    "title": abstract_source or "DuckDuckGo",
                    "url": abstract_url or "",
                    "description": abstract,
                }
            )

        # RelatedTopics entries
        for topic in raw.get("RelatedTopics", []):
            if not isinstance(topic, dict):
                continue
            if "Topics" in topic:
                # Category group — flatten first-level children
                for sub in topic["Topics"]:
                    if not isinstance(sub, dict) or not sub.get("Text"):
                        continue
                    results.append(
                        {
                            "title": sub.get("FirstURL", "").split("/")[-1]
                            or "",
                            "url": sub.get("FirstURL", ""),
                            "description": sub.get("Text", ""),
                        }
                    )
                    if len(results) >= limit:
                        break
                continue
            if not topic.get("Text"):
                continue
            results.append(
                {
                    "title": topic.get("FirstURL", "").split("/")[-1]
                    or topic.get("Result", "")[:60],
                    "url": topic.get("FirstURL", ""),
                    "description": topic.get("Text", ""),
                }
            )
            if len(results) >= limit:
                break

        if not results:
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"query": query, "results": [], "note": "No results found"},
                    indent=2,
                ),
            )

        output = json.dumps(
            {"query": query, "results": results[:limit]},
            indent=2,
        )
        return ToolResult(success=True, output=output)

    @staticmethod
    def _curl_fallback(query: str, limit: int) -> ToolResult | None:
        try:
            cmd = [
                "curl",
                "-s",
                "-G",
                "--data-urlencode",
                f"q={query}",
                "https://lite.duckduckgo.com/lite/",
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                # Minimal extraction: pull result snippets as plain text
                lines = [
                    ln.strip()
                    for ln in proc.stdout.splitlines()
                    if ln.strip()
                ]
                snippet = "\n".join(lines[: limit * 2])
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {"query": query, "results": [{"text": snippet}]},
                        indent=2,
                    ),
                )
        except Exception:
            pass
        return None



