"""The words we send to the model. Building the prompt is pure string work, so it is fully testable.

The rules in SYSTEM mirror what validators.py enforces: telling the model the rules makes it pass the first
time more often, and the validators still check every answer because a model can ignore instructions."""
from __future__ import annotations

import re

from . import config
from .channels import ChannelSpec, get_spec
from .schemas import Brief, CourseFacts, Objective

SYSTEM = f"""You are a careful marketing copywriter for {config.ACADEMY_NAME}, a training academy. \
You write honest, specific copy and you never invent facts.

Hard rules:
1. Use ONLY the course facts you are given.
2. Numbers: use only the numbers listed under "Numbers you may use". Write no other digits \
(no prices, dates, percentages, seat counts, ratings or years).
3. Never promise results, jobs, certificates or guarantees. Never say free, discount, accredited, endorsed or "the best". \
Never create urgency (limited seats, deadlines, "hurry").
4. No links, email addresses, phone numbers or social media handles.
5. No placeholders such as [LINK] or {{name}}. Write final text.
6. Mention only the channel you are writing for. Do not mention other platforms.
7. If a framework is given you may say the course is "aligned with" it. Never say accredited by.
8. Exception to rules 2 and 3: you may repeat words and numbers that appear in the OFFER or CALL TO ACTION.
9. Output exactly the format requested and nothing else: no introduction, no notes, no explanations."""

OBJECTIVE_GUIDE = {
    Objective.AWARENESS: "Make people aware that the course exists and curious about it. Do not pressure them to sign up.",
    Objective.LEADS: "Encourage people to ask for more information about the course.",
    Objective.REGISTRATIONS: "Encourage people to register for the course.",
}

LANGUAGE_GUIDE = {
    "en": "Write all copy in clear, friendly English.",
    "ar": ("Write all copy in simple, friendly Modern Standard Arabic. Keep the format markers and labels "
           "(### 1, SUBJECT:, BODY:, ...) in English exactly as shown; only the text after a label is Arabic. "
           "Course and framework names may stay in their original language."),
}

STRATEGY_SECTIONS = ("Goal", "Message", "Channel plan", "Timeline", "Measuring results")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def numbers_hint(brief: Brief, course: CourseFacts) -> str:
    """The numbers the model may write: the course hours, the module count and any the user typed."""
    found = [str(course.total_hours), str(len(course.module_titles))]
    found += _NUMBER.findall(" ".join(x for x in (brief.offer, brief.cta) if x))
    return ", ".join(dict.fromkeys(found))


def course_block(course: CourseFacts) -> str:
    lines = ["COURSE FACTS", f"Title: {course.title}", f"Level: {course.level}",
             f"Training hours: {course.total_hours}",
             f"Modules ({len(course.module_titles)}): " + "; ".join(course.module_titles)]
    if course.outcomes:
        lines += ["Learning outcomes:"] + [f"- {o}" for o in course.outcomes]
    if course.capstone:
        lines.append(f"Capstone project: {course.capstone}")
    if course.framework:
        lines.append(f"Framework: the course is aligned with {course.framework}")
    if course.audience:
        lines.append(f"The course was designed for: {course.audience}")
    return "\n".join(lines)


def campaign_block(brief: Brief, course: CourseFacts, *, with_budget: bool = False) -> str:
    lines = ["CAMPAIGN", f"Audience to speak to: {brief.audience}",
             f"Objective: {brief.objective.value}. {OBJECTIVE_GUIDE[brief.objective]}",
             f"OFFER: {brief.offer or 'none given'}", f"CALL TO ACTION: {brief.cta or 'none given'}",
             f"Numbers you may use: {numbers_hint(brief, course)}"]
    if with_budget:
        lines.append(f"Budget: {brief.budget:,} {brief.currency}" if brief.budget else "Budget: none given")
    return "\n".join(lines)


def _format_example(spec: ChannelSpec) -> str:
    one = "\n".join(f"{label}: ..." for label in spec.labels)
    return f"### 1\n{one}\n### 2\n{one}\n(continue until you have written all {spec.variations} variations)"


def channel_prompt(spec: ChannelSpec, brief: Brief, course: CourseFacts) -> str:
    parts = "\n".join(f"- {p.label} ({'required' if p.required else 'optional'}, at most {p.max_chars} characters)"
                      for p in spec.parts)
    if spec.cta_in_body and brief.cta:
        cta_rule = f'The BODY of every variation must contain this call to action word for word: "{brief.cta}"'
    elif brief.cta:
        cta_rule = f'Where it fits, use this call to action word for word: "{brief.cta}"'
    else:
        cta_rule = "No call to action was given: end with a natural invitation. Do not add a link."
    return "\n\n".join([
        course_block(course), campaign_block(brief, course),
        f"WRITE\nChannel: {spec.name['en']}. {spec.description}\n"
        f"Write exactly {spec.variations} variations. Make them clearly different in angle and wording.\n"
        f"Each variation has these parts:\n{parts}\n{cta_rule}\n{LANGUAGE_GUIDE[brief.language]}",
        f"FORMAT (follow exactly)\n{_format_example(spec)}"])


def strategy_prompt(brief: Brief, course: CourseFacts) -> str:
    channels = ", ".join(get_spec(c.value).name["en"] for c in brief.channels)
    sections = list(STRATEGY_SECTIONS) + (["Budget"] if brief.budget else [])
    if brief.budget:
        money = ("You may suggest how to split the budget using PERCENTAGES only. Never write other money "
                 "amounts.")
    else:
        money = "No budget was given: do not mention money or costs."
    return "\n\n".join([
        course_block(course), campaign_block(brief, course, with_budget=True),
        "WRITE\nWrite a simple, practical campaign strategy in Markdown, about 200 to 350 words.\n"
        f"Use these sections as level-2 headings (## ...), in this order: {', '.join(sections)}.\n"
        f"Recommend ONLY these channels: {channels}. Do not suggest any other platform.\n"
        "Timing advice is welcome (for example 'Week 1-2'), but do not claim anything about the course's "
        f"duration beyond the facts above.\n{money}\n"
        "Say how to compare the variations (A/B testing, calling them variation A and variation B) and which simple "
        "numbers to track, without inventing targets.\n"
        f"{LANGUAGE_GUIDE[brief.language]} Write the headings in the same language as the text."])


def retry_message(problems: list[str], previous: str, limit: int = 12) -> str:
    shown = "\n".join(f"- {p}" for p in problems[:limit])
    more = f"\n(and {len(problems) - limit} more)" if len(problems) > limit else ""
    return ("\n\nYour previous answer was rejected for these reasons:\n" + shown + more +
            "\n\nYour previous answer:\n" + previous.strip() +
            "\n\nWrite the complete answer again in the same format, fixing every problem. No notes.")