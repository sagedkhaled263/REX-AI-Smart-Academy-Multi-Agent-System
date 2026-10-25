"""The RFP research pipeline: search -> extract -> filter -> dedupe -> store -> notify."""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Callable
from urllib.parse import urlparse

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


def run(search_fn: SearchFn, extract_fn: ExtractFn, store: TenderStore,
        send_email: notify_mod.SendFn | None = None, today: date | None = None,
        queries: list[tuple[str, str]] | None = None,
        progress: Callable[[int, int], None] | None = None, rescan: bool = False,
        prefs: SearchPrefs | None = None) -> RunReport:
    today = today or date.today()
    prefs = prefs or SearchPrefs()
    report = RunReport(scope=prefs.describe())
    hits = search_mod.collect(search_fn, queries or search_mod.build_queries(prefs), report.errors)
    report.searched = len(hits)
    known = store.fingerprints()

    def note(hit: dict, raw, verdict: str) -> None:
        """One debug row per search result, so every decision can be checked by eye. Judged pages are remembered."""
        row = {"verdict": verdict, "page title": hit["title"], "url": hit["url"], "query": hit["query"]}
        if raw is not None:
            row |= {"is_tender": raw.is_tender, "is_relevant": raw.is_relevant, "title": raw.title,
                    "issuer": raw.organization, "country": raw.country, "deadline": raw.deadline,
                    "category": raw.category}
        report.trace.append(row)
        if verdict == "KEPT" or verdict.startswith("rejected"):   # errors / limits are retried next run
            store.mark_seen(hit["url"], verdict, today.isoformat())

    seen = {} if rescan else store.seen_urls(today.isoformat())
    fresh: list[dict] = []
    for hit in hits:   # free checks first: only pages that need a judgement cost model tokens
        reason = filters.prefilter_reason(hit["url"], hit["title"])
        if reason:
            report.reject(f"skipped before model: {reason}")
            note(hit, None, f"skipped: {reason}")
        elif hit["url"] in seen:
            report.seen_before += 1
            note(hit, None, f"skipped: seen before ({seen[hit['url']]})")
        else:
            fresh.append(hit)

    if prefs.focus:   # organizations / sectors to prioritize read first, so the result cap never cuts them
        fresh.sort(key=lambda h: not filters.matches_focus(h, prefs.focus))
    if prefs.eligibility:
        for h in fresh:
            h["must_meet"] = f"\nEligibility the academy must satisfy: {prefs.eligibility}"

    batch = fresh[:config.MAX_RESULTS_TO_ANALYZE]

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

    for hit in fresh[config.MAX_RESULTS_TO_ANALYZE:]:
        note(hit, None, "not analysed (over the result limit)")

    for hit, (raw, exc) in zip(batch, extracted):
        if isinstance(exc, DailyLimitReached):
            note(hit, None, "not analysed (daily token limit reached)")
            continue
        report.analyzed += 1
        if exc is not None:
            report.errors.append(f"extraction failed for {hit['url']}: {exc}")
            note(hit, None, f"error: {str(exc)[:80]}")
            continue
        reason = filters.reject_reason(raw, today, hit["url"], hit["title"])
        if reason:
            report.reject(reason)
            note(hit, raw, f"rejected: {reason}")
            continue
        country = filters.normalize_country(raw.country, hit["url"])
        reason = filters.preference_reject_reason(raw, country, prefs)
        if reason:   # depends on today's answers, so the page is NOT remembered as rejected
            report.reject(reason)
            note(hit, raw, f"filtered by your answers: {reason}")
            continue
        host = (urlparse(hit["url"]).hostname or "").removeprefix("www.")
        issuer = (raw.organization or "").strip() or f"Not stated ({host})"   # keep the tender; the model missed the issuer
        fp = filters.fingerprint(raw.title, issuer, country)
        if filters.is_duplicate(fp, known):
            report.reject("duplicate")
            note(hit, raw, "rejected: duplicate")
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
            note(hit, raw, "KEPT")
        else:
            report.reject("duplicate")
            note(hit, raw, "rejected: duplicate")

    report.email = notify_mod.notify(report.new, send_email)
    return report


def build_default():
    """Real search + real model + the default database. Needs TAVILY_API_KEY and GROQ_API_KEY."""
    from .extract import make_extractor, make_llm
    return search_mod.make_tavily_search(), make_extractor(make_llm()), TenderStore()
