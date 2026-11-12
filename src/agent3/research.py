"""Web research step (Tavily). Builds queries in code, searches, filters, de-duplicates, and
returns SourceRef objects. The LLM never invents sources: it can only cite ids created here."""
from __future__ import annotations

from datetime import date
from typing import Callable
from urllib.parse import urlparse

from . import config
from .schemas import CurriculumRequest, SourceRef

# A search function: query -> list of {"title", "url", "content"} dicts.
SearchFn = Callable[[str], list[dict]]
CAPS = {"topic": config.MAX_TOPIC_SOURCES, "framework": config.MAX_FRAMEWORK_SOURCES}


class SearchUnavailable(RuntimeError):
    """Every search query failed (quota used up, bad key, no network) and we have no sources."""


def build_queries(req: CurriculumRequest, feedback: str | None = None) -> list[tuple[str, str]]:
    """Returns (kind, query) pairs. Deterministic on purpose: cheap, testable, cannot hallucinate.
    After a reviewer's change request only ONE new query runs, which saves Tavily credits."""
    if feedback:
        return [("topic", f"{req.course_title} {feedback}")]
    year = date.today().year
    level = req.skill_level.value.lower()
    where = " ".join(x for x in (req.industry, req.country) if x)
    queries = [
        ("topic", f"{req.course_title} course syllabus curriculum {level} {where}".strip()),
        ("topic", f"{req.course_title} course outline modules learning outcomes"),
        ("topic", f"{req.course_title} skills required job market {year} {where}".strip()),
    ]
    if req.required_assessments:
        queries.append(("topic", f"{req.course_title} {req.required_assessments} assessment project"))
    if req.framework:
        queries.append(("framework", f"{req.framework} official syllabus learning objectives"))
        queries.append(("framework", f"{req.framework} exam guide topics requirements"))
    return queries


def _domain(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def _allowed(url: str) -> bool:
    d = _domain(url)
    if not d or not url.startswith(("http://", "https://")):
        return False
    if any(d == b or d.endswith("." + b) for b in config.BLOCKED_DOMAINS):
        return False
    if config.APPROVED_DOMAINS:
        return any(d == a or d.endswith("." + a) for a in config.APPROVED_DOMAINS)
    return True


def research(req: CurriculumRequest, search_fn: SearchFn, feedback: str | None = None,
             existing: list[SourceRef] | None = None) -> list[SourceRef]:
    """Returns existing + new sources. Existing ids never change, so citations stay valid
    across review rounds. Each kind has its own cap so framework pages are never crowded out.
    Raises SearchUnavailable only if every query failed AND there are no sources at all."""
    sources = list(existing or [])
    seen = {s.url for s in sources}
    counts = {k: sum(1 for s in sources if s.kind == k) for k in CAPS}
    today = date.today().isoformat()
    queries = build_queries(req, feedback)
    failures: list[Exception] = []
    for kind, q in queries:
        try:
            results = search_fn(q)
        except Exception as exc:  # one failed query must not kill the run
            print(f"[research] query failed: {q!r}: {exc}")
            failures.append(exc)
            continue
        for r in results:
            url = (r.get("url") or "").strip()
            text = (r.get("content") or "").strip()
            if url in seen or not text or not _allowed(url) or counts[kind] >= CAPS[kind]:
                continue
            seen.add(url)
            counts[kind] += 1
            sources.append(SourceRef(id=f"S{len(sources) + 1}", kind=kind, url=url,
                                     title=(r.get("title") or url).strip(),
                                     snippet=text[:config.SNIPPET_CHARS], retrieved_at=today))
    if failures and len(failures) == len(queries) and not sources:
        raise SearchUnavailable(
            f"All {len(queries)} web searches failed, so no sources could be collected. "
            f"Last error: {failures[-1]}. Check TAVILY_API_KEY, your Tavily credits "
            f"(app.tavily.com) and your internet connection.")
    return sources


def make_tavily_search() -> SearchFn:
    """Real search. Needs TAVILY_API_KEY (pip install langchain-tavily)."""
    from langchain_tavily import TavilySearch

    tool = TavilySearch(
        max_results=config.RESULTS_PER_QUERY, search_depth=config.TAVILY_SEARCH_DEPTH, topic="general",
        include_domains=config.APPROVED_DOMAINS or None,
        exclude_domains=config.BLOCKED_DOMAINS or None,
        tavily_api_key=config.require_env("TAVILY_API_KEY"),
    )

    def search(query: str) -> list[dict]:
        out = tool.invoke({"query": query})
        return out.get("results", []) if isinstance(out, dict) else []
    return search