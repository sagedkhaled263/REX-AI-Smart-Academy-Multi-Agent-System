"""Web search step. Queries are built in code (cheap, testable). English + Arabic, per country."""
from __future__ import annotations

from datetime import date
from typing import Callable
from urllib.parse import urlparse

from . import config

SearchFn = Callable[[str], list[dict]]  # query -> [{"title", "url", "content"}]

_TERMS_EN = ["training services tender RFP", "IT training RFQ", "digital transformation training RFP",
             "professional development programs tender", "corporate learning training provider RFP",
             "technical training tender call for proposals"]
_TERMS_AR = {"Egypt": ["مناقصة تدريب مصر", "طلب عروض خدمات تدريب مصر"],
             "Saudi Arabia": ["منافسة تدريب السعودية", "طلب عروض برامج تدريبية السعودية"]}
_PLACE = {"Egypt": "Egypt", "Saudi Arabia": "Saudi Arabia"}


class SearchUnavailable(RuntimeError):
    """Every query failed (quota, bad key, no network) and nothing was collected."""


def build_queries() -> list[tuple[str, str]]:
    """Returns (country, query). Interleaved so a small QUERIES_PER_COUNTRY still covers EN and AR."""
    year = date.today().year
    out: list[tuple[str, str]] = []
    for country in config.COUNTRIES:
        qs = [f"{t} {_PLACE[country]} {year}" for t in _TERMS_EN]
        ar = _TERMS_AR[country]
        mixed = [x for pair in zip(qs, ar + qs[len(ar):]) for x in pair][:config.QUERIES_PER_COUNTRY]
        out += [(country, q) for q in dict.fromkeys(mixed)]
    return out


def _blocked(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    return (not url.startswith(("http://", "https://"))
            or any(host == b or host.endswith("." + b) for b in config.BLOCKED_DOMAINS))


def collect(search_fn: SearchFn, queries: list[tuple[str, str]] | None = None,
            errors: list[str] | None = None) -> list[dict]:
    """Runs the queries, drops blocked/empty/duplicate URLs. Each hit gets a 'query' key."""
    queries = queries or build_queries()
    errors = errors if errors is not None else []
    seen: set[str] = set()
    hits: list[dict] = []
    failed = 0
    for country, q in queries:
        try:
            results = search_fn(q)
        except Exception as exc:  # one failed query must not kill the run
            failed += 1
            errors.append(f"search failed for {q!r}: {exc}")
            continue
        for r in results:
            url = (r.get("url") or "").strip()
            # The snippet is often a one-line teaser with no deadline; the full page text has it.
            text = (r.get("raw_content") or r.get("content") or "").strip()
            if not text or url in seen or _blocked(url):
                continue
            seen.add(url)
            hits.append({"title": (r.get("title") or url).strip(), "url": url,
                         "content": text[:config.SNIPPET_CHARS], "query": q, "country": country})
    if failed == len(queries) and not hits:
        raise SearchUnavailable(f"All {len(queries)} searches failed. Last error: {errors[-1]}. "
                                f"Check TAVILY_API_KEY, your Tavily credits and your connection.")
    return balance(hits)


def balance(hits: list[dict]) -> list[dict]:
    """Alternate countries (Egypt, Saudi, Egypt, ...) so a result cap never cuts one country entirely."""
    by_country: dict[str, list[dict]] = {}
    for h in hits:
        by_country.setdefault(h.get("country", ""), []).append(h)
    out: list[dict] = []
    queues = list(by_country.values())
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


def make_tavily_search() -> SearchFn:
    from langchain_tavily import TavilySearch

    tool = TavilySearch(max_results=config.RESULTS_PER_QUERY, search_depth=config.TAVILY_SEARCH_DEPTH,
                        topic="general", include_raw_content="text", exclude_domains=config.BLOCKED_DOMAINS or None,
                        tavily_api_key=config.require_env("TAVILY_API_KEY"))

    def search(query: str) -> list[dict]:
        out = tool.invoke({"query": query})
        return out.get("results", []) if isinstance(out, dict) else []
    return search
