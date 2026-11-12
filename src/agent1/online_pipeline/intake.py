"""Chat version of the REX Assistant's intake form (brief, section 10): the same six questions, one by one.
The conversation itself is run by src/intake/engine.py; this file only declares the questions.
The result is the same `LeadProfile` the form builds. Every question is optional: **skip**, or an answer such as
"doesn't matter", means no preference."""
from __future__ import annotations

from src.intake import engine as e

from .profile import _ANY, DELIVERY_CHOICES, QUESTIONS, LeadProfile

MAX_BUDGET, MAX_HOURS = 1_000_000, 5000


def _or_any(parse):
    """"doesn't matter" is a valid answer to every question: it means no preference (stored as empty)."""
    def wrapped(raw: str):
        if raw.strip().casefold().rstrip(".!") in _ANY:
            return None
        return parse(raw)
    return wrapped


def _shown(value) -> str:
    return "Doesn't matter" if value in (None, "", 0) else str(value)


def build_intake(levels: list[str]) -> e.Intake:
    levels_opts = tuple((v, v) for v in levels)
    delivery_opts = tuple((v, v) for v in DELIVERY_CHOICES)

    def build(answers: dict) -> LeadProfile:
        return LeadProfile.from_answers(levels, answers.get("background", ""), answers.get("career_path", ""),
                                        answers.get("skill_level", ""), answers.get("delivery", ""),
                                        answers.get("budget"), answers.get("hours"))

    return e.Intake(
        title="REX Assistant",
        intro=("Hi! Before we start, a few quick questions so I can suggest the right course. "
               "Type **skip** (or \"doesn't matter\") for any you like. You can also type **back** or **help**."),
        build=build,
        questions=[
            e.Question("background", "Background", QUESTIONS["background"], _or_any(e.text(1, 200)), optional=True,
                       hint="For example: nurse, computer science student", show=_shown),
            e.Question("career_path", "Career path", QUESTIONS["career_path"], _or_any(e.text(1, 200)), optional=True,
                       hint="For example: data analyst", show=_shown),
            e.Question("skill_level", "Skill level", QUESTIONS["skill_level"], _or_any(e.choice(list(levels_opts))),
                       optional=True, options=levels_opts, show=_shown),
            e.Question("delivery", "Format", QUESTIONS["delivery"], _or_any(e.choice(list(delivery_opts))),
                       optional=True, options=delivery_opts, show=_shown),
            e.Question("budget", "Budget (EGP)", QUESTIONS["budget"], _or_any(e.integer(1, MAX_BUDGET)), optional=True,
                       hint="A whole number, for example 5000", show=_shown),
            e.Question("hours", "Total hours", QUESTIONS["time"], _or_any(e.integer(1, MAX_HOURS)), optional=True,
                       hint="A whole number, for example 40", show=_shown),
        ])
