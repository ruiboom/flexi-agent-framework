"""Web search + fetch tools.

`web_search` uses DuckDuckGo (no API key needed). `web_fetch` retrieves a URL
and runs it through trafilatura for a clean text extraction. Both are
synchronous LangChain tools — fine for our scale; could be made async later.
"""
from __future__ import annotations

import json

import httpx
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from flexi_core.tools.registry import ToolContext, register_tool


class _SearchArgs(BaseModel):
    query: str = Field(..., description="Search query.")
    max_results: int = Field(5, ge=1, le=10, description="Number of results to return (1-10).")


class _FetchArgs(BaseModel):
    url: str = Field(..., description="Absolute URL to fetch (http/https only).")


WEB_FETCH_MAX_BYTES = 800_000
WEB_FETCH_TIMEOUT = 15.0
WEB_FETCH_OUTPUT_CAP = 30_000


@register_tool("web_search")
def _factory_search(_ctx: ToolContext) -> StructuredTool:
    def web_search(query: str, max_results: int = 5) -> str:
        """Search DuckDuckGo and return top results as JSON list of {title, url, snippet}."""
        try:
            from ddgs import DDGS
        except ImportError:
            try:
                from duckduckgo_search import DDGS  # legacy import name
            except ImportError as e:
                return f"web_search unavailable: {e}"
        results: list[dict[str, str]] = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results):
                results.append(
                    {
                        "title": r.get("title", ""),
                        "url": r.get("href") or r.get("url") or "",
                        "snippet": r.get("body", ""),
                    }
                )
        return json.dumps(results, ensure_ascii=False)

    return StructuredTool.from_function(
        func=web_search,
        name="web_search",
        description="Search DuckDuckGo. Returns top results as JSON list of {title, url, snippet}.",
        args_schema=_SearchArgs,
    )


@register_tool("web_fetch")
def _factory_fetch(_ctx: ToolContext) -> StructuredTool:
    def web_fetch(url: str) -> str:
        """Fetch a URL and return cleaned, readable text content."""
        if not (url.startswith("http://") or url.startswith("https://")):
            return "error: only http/https URLs are supported"
        try:
            with httpx.Client(
                timeout=WEB_FETCH_TIMEOUT,
                follow_redirects=True,
                headers={"User-Agent": "flexi-agent/0.2 (web_fetch)"},
            ) as client:
                resp = client.get(url)
                resp.raise_for_status()
                content_type = resp.headers.get("content-type", "")
                body = resp.content[:WEB_FETCH_MAX_BYTES]
        except httpx.HTTPError as e:
            return f"fetch error: {e}"

        if "text/html" in content_type or "application/xhtml" in content_type:
            try:
                import trafilatura

                extracted = trafilatura.extract(
                    body.decode("utf-8", errors="replace"),
                    include_comments=False,
                    include_tables=True,
                )
                text = extracted or body.decode("utf-8", errors="replace")
            except Exception as e:  # noqa: BLE001
                text = f"[trafilatura failed: {e}]\n" + body.decode("utf-8", errors="replace")
        else:
            text = body.decode("utf-8", errors="replace")

        if len(text) > WEB_FETCH_OUTPUT_CAP:
            text = text[:WEB_FETCH_OUTPUT_CAP] + f"\n\n[...truncated at {WEB_FETCH_OUTPUT_CAP} chars]"
        return text

    return StructuredTool.from_function(
        func=web_fetch,
        name="web_fetch",
        description="Fetch a URL and return cleaned, readable text (HTML extracted with trafilatura).",
        args_schema=_FetchArgs,
    )
