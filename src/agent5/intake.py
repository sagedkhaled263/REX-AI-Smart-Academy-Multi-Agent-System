"""Chat version of the Agent 5 form. Same questions, same `Brief`. The conversation itself is run by the
shared engine in src/intake/engine.py; this file only declares the questions and how answers are read.

The flow depends on runtime data (which approved courses exist), so it is built per session with
`build_intake(course_options)`. Order follows the spec: course, audience, platforms, objective, budget,
offer, call to action; the language comes last."""
from __future__ import annotations

import re

from src.intake import engine as e

from . import channels, config
from .courses import CourseError
from .schemas import Brief, Objective

LANG_OPTIONS = (("en", "English"), ("ar", "العربية (Arabic)"))
OBJECTIVE_OPTIONS = ((Objective.AWARENESS.value, "Awareness: people learn the course exists"),
                     (Objective.LEADS.value, "Leads: people ask for more information"),
                     (Objective.REGISTRATIONS.value, "Registrations: people sign up"))

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ALL = {"all", "everything", "الكل", "كل"}
_ONLY_NUMBERS = re.compile(r"[\d\s,;،&]+")                       # '1, 3 5' or '2،4'
_SEPARATORS = re.compile(r"[,;،\n]+")
_AMOUNT = re.compile(r"(?P<n>\d[\d,]*)")
_CODE = re.compile(r"[A-Za-z]{3}")


def channel_parser(options: list[tuple[str, str]]) -> e.Parser:
    """Several platforms in one answer: '1, 3, 5', '2 4', 'whatsapp, email' or 'all'. Returns channel keys."""
    pick = e.choice(options)

    def parse(raw: str) -> list[str]:
        said = raw.strip().translate(_DIGITS)
        if said.casefold() in _ALL:
            return [key for key, _ in options]
        if _ONLY_NUMBERS.fullmatch(said):
            tokens = re.findall(r"\d+", said)
        else:
            tokens = [t.strip() for t in _SEPARATORS.split(said) if t.strip()]
        if not tokens:
            raise ValueError("Please choose at least one platform, for example 1, 3 (or type all).")
        keys: list[str] = []
        for token in tokens:
            try:
                key = pick(token)
            except ValueError:
                raise ValueError(f"I did not understand '{token[:30]}'. Use the numbers, for example 1, 3 (or type all).") from None
            if key not in keys:
                keys.append(key)
        return keys
    return parse


def budget_parser(raw: str) -> tuple[int, str]:
    """'5000', '5,000 EGP' or 'USD 800' -> (amount, currency). The currency defaults to the academy's."""
    said = raw.strip().translate(_DIGITS)
    amount = _AMOUNT.search(said)
    if not amount:
        raise ValueError("Please send the budget as a whole number, for example 5000 or 800 USD.")
    after = said[amount.end():]
    if after.startswith("."):
        raise ValueError("Please use a whole number without decimals, for example 5000.")
    code = (said[:amount.start()] + " " + after).strip().upper()
    if code and not _CODE.fullmatch(code):
        raise ValueError("After the amount you may add a 3-letter currency code such as EGP or USD.")
    value = int(amount.group("n").replace(",", ""))
    if not 1 <= value <= config.MAX_BUDGET:
        raise ValueError(f"Please choose a budget between 1 and {config.MAX_BUDGET:,}.")
    return value, code or config.DEFAULT_CURRENCY


def _show_budget(value) -> str:
    return "-" if not value else f"{value[0]:,} {value[1]}"


def build_intake(course_options: list[tuple[str, str]]) -> e.Intake:
    """course_options: (course_id, label) from `courses.course_options()`."""
    if not course_options:
        raise CourseError("There is no approved curriculum yet. Approve one in Curriculum Research first.")
    labels = dict(course_options)
    platform_options = tuple(channels.options("en"))
    platform_names = dict(platform_options)

    def build(answers: dict) -> Brief:
        budget = answers.get("budget")
        return Brief(course_id=answers["course"], audience=answers["audience"], channels=answers["channels"],
                     objective=answers["objective"], budget=budget[0] if budget else None,
                     currency=budget[1] if budget else config.DEFAULT_CURRENCY,
                     offer=answers.get("offer"), cta=answers.get("cta"), language=answers["language"])

    return e.Intake(
        title="AI Marketing", build=build,
        intro="Hi! I'll ask a few questions, then write your campaign: strategy, messages and headlines. "
              "Nothing is sent or published until you approve it.",
        questions=[
            e.Question("course", "Course", "Which approved course is this campaign for?",
                       e.choice(list(course_options)), options=tuple(course_options),
                       show=lambda v: labels.get(v, str(v))),
            e.Question("audience", "Target audience", "Who do you want to reach?",
                       e.text(3, config.MAX_AUDIENCE_CHARS), hint="For example: Hospital nurses new to coding"),
            e.Question("channels", "Platforms", "Which platforms do you want content for?",
                       channel_parser(list(platform_options)), options=platform_options,
                       hint="Send the numbers, for example 1, 3, or type all.",
                       show=lambda v: ", ".join(platform_names.get(k, k) for k in v)),
            e.Question("objective", "Objective", "What is the goal of this campaign?",
                       e.choice(list(OBJECTIVE_OPTIONS)), options=OBJECTIVE_OPTIONS,
                       show=lambda v: dict(OBJECTIVE_OPTIONS).get(v, str(v)).split(":")[0]),
            e.Question("budget", "Budget", "What is your budget?", budget_parser, optional=True,
                       hint=f"A whole number, for example 5000 or 800 USD (the default currency is "
                            f"{config.DEFAULT_CURRENCY}). Skip if there is no paid budget.",
                       show=_show_budget),
            e.Question("offer", "Offer", "Is there a real offer to mention?", e.text(3, config.MAX_OFFER_CHARS),
                       optional=True,
                       hint="Only something that really exists, such as 'Registration closes next month'. "
                            "I never invent discounts, so skip if there is none."),
            e.Question("cta", "Call to action", "What should people do?", e.text(2, config.MAX_CTA_CHARS),
                       optional=True,
                       hint="For example: Register today. If you skip, I will suggest 3 options."),
            e.Question("language", "Language", "Which language should the campaign be written in?",
                       e.choice(list(LANG_OPTIONS)), options=LANG_OPTIONS,
                       show=lambda v: dict(LANG_OPTIONS).get(v, str(v))),
        ])