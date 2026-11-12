"""LangGraph workflow for Agent 2 (RFP & Tender Research), the same pattern as Agents 3, 4 and 5.

    search -> prefilter -+-> extract -> judge -> notify -> END
                         +----------------------^         (nothing left to read: straight to notify)

  search     run the web searches (queries built in code, English + Arabic, per country)
  prefilter  free checks first: blocked/irrelevant pages and pages judged recently are skipped without a model call
  extract    the only model step: read each remaining page and fill RawExtraction (several pages in parallel)
  judge      expiry, country, preferences, duplicates, then store the new tenders
  notify     one alert email for the run

There is no human review step in this workflow, so it runs without a checkpointer; the tender database
(TenderStore) is its memory. The logic inside each node is the logic the old `run()` function had.
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Callable, TypedDict
from urllib.parse import urlparse

from langgraph.graph import END, START, StateGraph

from . import config, filters, notify as notify_mod, search as search_mod
from .extract import ExtractFn
from .schemas import RunReport, SearchPrefs, Tender
from .search import SearchFn
from .store import TenderStore


class DailyLimitReached(Exception):
    """Groq's tokens-per-day budget is used up; retrying now is pointless."""


def daily_limit_message(exc: Exception) -> str | None:
    """'Groq daily token limit reached; try again in 10m43s' for a 429 on tokens per day, else None."""
    text = str(exc)
    if "429" not in text or "per day" not in text:
        return None
    wait = re.search(r"try again in ([0-9hms.]+)", text)
    return "Groq daily token limit reached" + (f"; try again in {wait[1].rstrip('.')}" if wait else "")


class AgentState(TypedDict, total=False):
    prefs: SearchPrefs
    queries: list[tuple[str, str]] | None   # None = build them from the preferences
    rescan: bool                            # True = re-read pages the model already judged recently
    report: RunReport                       # filled in as the run goes; the final result
    hits: list[dict]                        # search results
    known: list[str]                        # fingerprints of tenders already stored
    fresh: list[dict]                       # results that still need a judgement
    batch: list[dict]                       # the part of `fresh` that fits the result limit
    extracted: list[tuple]                  # (RawExtraction | None, error | None) per batch item


def build_graph(search_fn: SearchFn, extract_fn: ExtractFn, store: TenderStore,
                send_email: notify_mod.SendFn | None = None, today: date | None = None,
                progress: Callable[[int, int], None] | None = None):
    today = today or date.today()

    def note(report: RunReport, hit: dict, raw, verdict: str) -> None:
        """One debug row per search result, so every decision can be checked by eye. Judged pages are remembered."""
        row = {"verdict": verdict, "page title": hit["title"], "url": hit["url"], "query": hit["query"]}
        if raw is not None:
            row |= {"is_tender": raw.is_tender, "is_relevant": raw.is_relevant, "title": raw.title,
                    "issuer": raw.organization, "country": raw.country, "deadline": raw.deadline,
                    "category": raw.category}
        report.trace.append(row)
        if verdict == "KEPT" or verdict.startswith("rejected"):   # errors / limits are retried next run
            store.mark_seen(hit["url"], verdict, today.isoformat())

    def search_node(s: AgentState) -> dict:
        prefs = s["prefs"]
        report = RunReport(scope=prefs.describe())
        hits = search_mod.collect(search_fn, s.get("queries") or search_mod.build_queries(prefs), report.errors)
        report.searched = len(hits)
        return {"report": report, "hits": hits, "known": store.fingerprints()}

    def prefilter_node(s: AgentState) -> dict:
        prefs, report = s["prefs"], s["report"]
        seen = {} if s.get("rescan") else store.seen_urls(today.isoformat())
        fresh: list[dict] = []
        for hit in s["hits"]:   # free checks first: only pages that need a judgement cost model tokens
            reason = filters.prefilter_reason(hit["url"], hit["title"])
            if reason:
                report.reject(f"skipped before model: {reason}")
                note(report, hit, None, f"skipped: {reason}")
            elif hit["url"] in seen:
                report.seen_before += 1
                note(report, hit, None, f"skipped: seen before ({seen[hit['url']]})")
            else:
                fresh.append(hit)
        if prefs.focus:   # organizations / sectors to prioritize read first, so the result cap never cuts them
            fresh.sort(key=lambda h: not filters.matches_focus(h, prefs.focus))
        if prefs.eligibility:
            for h in fresh:
                h["must_meet"] = f"\nEligibility the academy must satisfy: {prefs.eligibility}"
        return {"fresh": fresh, "batch": fresh[:config.MAX_RESULTS_TO_ANALYZE]}

    def after_prefilter(s: AgentState) -> str:
        return "extract" if s["batch"] else "notify"

    def extract_node(s: AgentState) -> dict:
        report, batch = s["report"], s["batch"]
        stop = threading.Event()   # set once the daily token budget is gone: skip the remaining calls

        def safe_extract(hit: dict):
            if stop.is_set():
                return None, DailyLimitReached()
            try:
                try:
                    return extract_fn(hit), None
                except Exception as first:
                    if "429" not in str(first) or daily_limit_message(first):
                        raise
                    time.sleep(config.RATE_LIMIT_WAIT)   # per-minute limit: it clears within a minute, so try once more
                    return extract_fn(hit), None
            except Exception as exc:  # a bad page or a model error skips ONE result
                message = daily_limit_message(exc)
                if message:
                    stop.set()
                    report.stopped = message
                    return None, DailyLimitReached(message)
                return None, exc

        # The model calls are network-bound (~7s each), so run them side by side; results keep their order.
        with ThreadPoolExecutor(max_workers=config.EXTRACT_WORKERS) as pool:
            extracted = []
            for i, outcome in enumerate(pool.map(safe_extract, batch), 1):
                extracted.append(outcome)
                if progress:
                    progress(i, len(batch))
        for hit in s["fresh"][config.MAX_RESULTS_TO_ANALYZE:]:
            note(report, hit, None, "not analysed (over the result limit)")
        return {"extracted": extracted}

    def judge_node(s: AgentState) -> dict:
        report, prefs, known = s["report"], s["prefs"], s["known"]
        for hit, (raw, exc) in zip(s["batch"], s["extracted"]):
            if isinstance(exc, DailyLimitReached):
                note(report, hit, None, "not analysed (daily token limit reached)")
                continue
            report.analyzed += 1
            if exc is not None:
                report.errors.append(f"extraction failed for {hit['url']}: {exc}")
                note(report, hit, None, f"error: {str(exc)[:80]}")
                continue
            reason = filters.reject_reason(raw, today, hit["url"], hit["title"])
            if reason:
                report.reject(reason)
                note(report, hit, raw, f"rejected: {reason}")
                continue
            country = filters.normalize_country(raw.country, hit["url"])
            reason = filters.preference_reject_reason(raw, country, prefs)
            if reason:   # depends on today's answers, so the page is NOT remembered as rejected
                report.reject(reason)
                note(report, hit, raw, f"filtered by your answers: {reason}")
                continue
            host = (urlparse(hit["url"]).hostname or "").removeprefix("www.")
            issuer = (raw.organization or "").strip() or f"Not stated ({host})"   # keep the tender; the model missed the issuer
            fp = filters.fingerprint(raw.title, issuer, country)
            if filters.is_duplicate(fp, known):
                report.reject("duplicate")
                note(report, hit, raw, "rejected: duplicate")
                continue
            qual = raw.qualification if raw.qualification in ("likely", "possible", "unlikely", "unknown") else "unknown"
            tender = Tender(
                title=raw.title.strip(), organization=issuer, country=country,
                deadline=filters.parse_date(raw.deadline), publication_date=filters.parse_date(raw.publication_date),
                eligibility=(raw.eligibility or "Not stated").strip(), category=filters.normalize_category(raw.category),
                submission_url=hit["url"], documents=[d.strip() for d in raw.documents if d.strip()],
                summary=(raw.summary or "").strip() or raw.title.strip(), qualification=qual,
                qualification_reason=(raw.qualification_reason or "").strip(),
                status=filters.initial_status(country), fingerprint=fp,
                discovered_at=today.isoformat(), query=hit["query"])
            if store.add(tender):
                known.append(fp)
                report.new.append(tender)
                note(report, hit, raw, "KEPT")
            else:
                report.reject("duplicate")
                note(report, hit, raw, "rejected: duplicate")
        return {}

    def notify_node(s: AgentState) -> dict:
        s["report"].email = notify_mod.notify(s["report"].new, send_email)
        return {}

    g = StateGraph(AgentState)
    g.add_node("search", search_node)
    g.add_node("prefilter", prefilter_node)
    g.add_node("extract", extract_node)
    g.add_node("judge", judge_node)
    g.add_node("notify", notify_node)
    g.add_edge(START, "search")
    g.add_edge("search", "prefilter")
    g.add_conditional_edges("prefilter", after_prefilter, {"extract": "extract", "notify": "notify"})
    g.add_edge("extract", "judge")
    g.add_edge("judge", "notify")
    g.add_edge("notify", END)
    return g.compile()
