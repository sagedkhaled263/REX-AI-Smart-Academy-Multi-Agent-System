"""Rules enforced in CODE, never delegated to the LLM: country scope, expiry, relevance, duplicates."""
from __future__ import annotations

import re
from datetime import date, datetime
from difflib import SequenceMatcher
from urllib.parse import urlparse

from . import config
from .schemas import RawExtraction, SearchPrefs, Status

_COUNTRY_WORDS = {
    "Egypt": ("egypt", "egyptian", "cairo", "alexandria", "giza", "مصر", "المصرية", "القاهرة"),
    "Saudi Arabia": ("saudi", "ksa", "riyadh", "jeddah", "dammam", "السعودية", "سعودي", "الرياض", "جدة"),
}
_TLDS = {"Egypt": (".eg",), "Saudi Arabia": (".sa",)}


def normalize_country(value: str | None, url: str = "") -> str | None:
    """Maps free text to 'Egypt' / 'Saudi Arabia', or None when it is anything else (Europe, USA,
    unknown...). A bare 'Middle East' or an empty value is NOT accepted: strict scope."""
    text = (value or "").strip().lower()
    hits = {c for c, words in _COUNTRY_WORDS.items() if any(w in text for w in words)}
    if len(hits) == 1:
        return hits.pop()
    if hits:                        # mentions both: ambiguous, reject
        return None
    host = (urlparse(url).hostname or "").lower()
    for country, tlds in _TLDS.items():  # only used when the model gave no country at all
        if not text and any(host.endswith(t) for t in tlds):
            return country
    return None


_DATE_FORMATS = ("%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%d/%m/%Y", "%d-%m-%Y")


def parse_date(value: str | None) -> date | None:
    """ISO first; also 'July 19, 2026', '19 Jul 2026', '19/07/2026' in case the model ignores the format."""
    if not value:
        return None
    m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", value)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    text = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", value.strip(), flags=re.I)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def normalize_category(value: str | None) -> str | None:
    v = (value or "").strip().lower()
    for c in config.CATEGORIES:
        if v == c.lower():
            return c
    return None


_CLOSED_TITLE = re.compile(r"^\s*(closed|awarded|cancell?ed)\b|\b(closed|awarded|cancell?ed)\s+(tender|rfp|rfq|notice)\b",
                           re.I)


def reject_reason(raw: RawExtraction, today: date, url: str = "", page_title: str = "") -> str | None:
    """None = keep. Otherwise a short reason, counted in the run report."""
    if not raw.is_tender:
        return "not a tender notice"
    if not raw.is_open or _CLOSED_TITLE.search(page_title or ""):   # the title check backs up the model
        return "closed"
    if not raw.is_relevant or normalize_category(raw.category) is None:
        return "unrelated to training/education"
    if normalize_country(raw.country, url) is None:
        return "outside Egypt/Saudi Arabia"
    if not (raw.title or "").strip():   # a missing issuer is tolerated (pipeline fills "Not stated")
        return "missing title"
    deadline = parse_date(raw.deadline)
    if deadline is not None and deadline < today:
        return "expired"
    return None


_LANG_SEGMENTS = {"ar", "en", "ar-eg", "en-us", "ar-sa"}
_NON_NOTICE_SEGMENTS = {"blog", "blogs", "news", "insights", "articles", "article", "press", "courses", "course",
                        "trainings", "top-courses", "training-courses"}
_GUIDE_TITLE = re.compile(r"\b(ultimate|complete|practical|beginner'?s?) guide\b|\bbest .{0,40}courses\b|\bhow to\b"
                          r"|أكثر الدورات|دليلك", re.I)


def prefilter_reason(url: str, title: str = "") -> str | None:
    """Cheap checks before the model call (each model call costs ~2,000 daily tokens). Deliberately
    conservative: only pages that are never a tender notice. Listing pages are NOT skipped here."""
    parts = [p for p in (urlparse(url).path or "").lower().split("/") if p]
    if parts and parts[0] in _LANG_SEGMENTS:
        parts = parts[1:]
    if not parts and not urlparse(url).query:
        return "website homepage"
    if any(p in _NON_NOTICE_SEGMENTS for p in parts):
        return "blog / news / course catalogue page"
    if _GUIDE_TITLE.search(title or ""):
        return "guide or course article"
    return None


def preference_reject_reason(raw: RawExtraction, country: str, prefs: SearchPrefs) -> str | None:
    """Applies the user's answers. Unknown deadlines are kept, as everywhere else."""
    if prefs.countries and country not in prefs.countries:
        return "outside your selected countries"
    if prefs.categories and normalize_category(raw.category) not in prefs.categories:
        return "outside your selected categories"
    deadline = parse_date(raw.deadline)
    if deadline is not None:
        if prefs.deadline_from and deadline < prefs.deadline_from:
            return "deadline before your range"
        if prefs.deadline_until and deadline > prefs.deadline_until:
            return "deadline after your range"
    if prefs.eligibility and raw.qualification == "unlikely":
        return "does not meet your eligibility requirements"
    return None


def matches_focus(hit: dict, focus: str) -> bool:
    """True when the page mentions any word of the organizations / sectors the user wants prioritized."""
    words = [w for w in re.split(r"[\s,;/]+", focus.lower()) if len(w) >= 3]
    text = f"{hit.get('title', '')} {hit.get('content', '')}".lower()
    return any(w in text for w in words)


def initial_status(country: str) -> Status:
    return Status.FLAGGED if country == config.FLAG_IMMEDIATELY else Status.MONITORED


def _norm(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def fingerprint(title: str, organization: str, country: str) -> str:
    return f"{_norm(country)}|{_norm(organization)}|{_norm(title)}"


def is_duplicate(fp: str, known: list[str], threshold: float = 0.85) -> bool:
    """Exact match, or the same country+issuer with a near-identical title (re-posted notices)."""
    country, org, title = fp.split("|", 2)
    for k in known:
        kc, ko, kt = k.split("|", 2)
        if k == fp:
            return True
        if kc == country and SequenceMatcher(None, ko, org).ratio() >= threshold \
                and SequenceMatcher(None, kt, title).ratio() >= threshold:
            return True
    return False
