"""Chat version of the Agent 2 form: the brief's discovery questions (section 10), asked one by one.
Same six questions, same limits, same SearchPrefs as the form on the Tender Research page.
The conversation itself is run by src/intake/engine.py; this file only declares the questions.

Every question is optional: **skip** (or an answer such as "doesn't matter") means "search everything for this"."""
from __future__ import annotations

import re
from datetime import date

from src.intake import engine as e

from . import config
from .schemas import _ANY, SearchPrefs

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_SEPARATORS = re.compile(r"[,;،\n]+")


def multi_choice(options: tuple[str, ...]):
    """Several options in one answer: '1, 2', '2', a name ('egypt'), 'all', or "doesn't matter". Returns the chosen names
    (an empty list means "no preference" = search all of them)."""
    pick = e.choice([(o, o) for o in options])

    def parse(raw: str) -> list[str]:
        said = raw.strip().translate(_DIGITS)
        if said.casefold().rstrip(".!") in _ANY:
            return []
        tokens = re.findall(r"\d+", said) if re.fullmatch(r"[\d\s,;،]+", said) else [t.strip() for t in _SEPARATORS.split(said) if t.strip()]
        if not tokens:
            raise ValueError("Please send the numbers, for example 1, 2 (or type skip if it does not matter).")
        chosen: list[str] = []
        for token in tokens:
            try:
                name = pick(token)
            except ValueError:
                raise ValueError(f"I did not understand '{token[:30]}'. Use the numbers, for example 1, 2 (or type skip).") from None
            if name not in chosen:
                chosen.append(name)
        return chosen
    return parse


def date_parser(raw: str) -> date:
    said = raw.strip().translate(_DIGITS)
    if said.casefold().rstrip(".!") in _ANY:
        raise ValueError("Type **skip** if the date does not matter, or send it as YYYY-MM-DD, for example 2026-12-31.")
    try:
        return date.fromisoformat(said)
    except ValueError:
        raise ValueError("Please send the date as YYYY-MM-DD, for example 2026-12-31 (or type skip).") from None


def _show_list(value) -> str:
    return ", ".join(value) if value else "Doesn't matter (all)"


def _show_text(value) -> str:
    return value if value else "Doesn't matter"


def _show_date(value) -> str:
    return value.isoformat() if value else "Doesn't matter"


def _build(answers: dict) -> SearchPrefs:
    start, end = answers.get("deadline_from"), answers.get("deadline_until")
    if start and end and start > end:
        raise ValueError("deadline_until: the deadline range starts after it ends")
    return SearchPrefs(countries=answers.get("countries") or [], categories=answers.get("categories") or [],
                       focus=answers.get("focus") or "", eligibility=answers.get("eligibility") or "",
                       deadline_from=start, deadline_until=end)


def build_intake() -> e.Intake:
    countries = tuple(config.COUNTRIES)
    categories = tuple(config.CATEGORIES)
    return e.Intake(
        title="Tender Research",
        intro=("Hi! I'll ask a few questions to narrow the tender search, then search. Every question is optional: "
               "type **skip** (or \"doesn't matter\") and I search everything for it. "
               "You can also type **back** or **help** at any time."),
        build=_build,
        questions=[
            e.Question("countries", "Countries", "Which country should we search in?", multi_choice(countries),
                       optional=True, options=tuple((c, c) for c in countries),
                       hint="Send the numbers, for example 1, 2.", show=_show_list),
            e.Question("categories", "Categories", "What educational or training categories are relevant?",
                       multi_choice(categories), optional=True, options=tuple((c, c) for c in categories),
                       hint="Send the numbers, for example 1, 3.", show=_show_list),
            e.Question("focus", "Priority", "Are there particular organizations or sectors to prioritize?",
                       e.text(2, 200), optional=True, hint="For example: a ministry, a university, banking", show=_show_text),
            e.Question("eligibility", "Eligibility", "What eligibility requirements must be satisfied?",
                       e.text(2, 300), optional=True, hint="For example: locally registered company, accredited trainers",
                       show=_show_text),
            e.Question("deadline_from", "Deadline from", "Deadline range: from which date?", date_parser, optional=True,
                       hint="YYYY-MM-DD, for example 2026-12-01", show=_show_date),
            e.Question("deadline_until", "Deadline until", "Deadline range: until which date?", date_parser, optional=True,
                       hint="YYYY-MM-DD, for example 2027-03-31", show=_show_date),
        ])
