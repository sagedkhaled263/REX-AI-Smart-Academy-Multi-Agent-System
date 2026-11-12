"""Deterministic checks on generated text. The LLM proposes, this code disposes."""
from __future__ import annotations

import re

from .doc_types import SectionSpec
from .schemas import CourseInfo, Language

_ACCREDITATION_CLAIM = re.compile(
    r"\b(officially\s+accredited|is\s+accredited|accredited\s+by|certified\s+by|endorsed\s+by)\b"
    r"|معتمد(?:ة)?\s+من|اعتماد\s+رسمي", re.I)
_NUMBERED_ITEM = re.compile(r"^\s*(?:\d+\s*[.)]|[Qq]\s*\d+\s*[.:)]|س\s*\d+\s*[.:)])\s+", re.M)
_ANSWER = re.compile(r"answer|الإجابة|الاجابة|الجواب", re.I)
_ARABIC = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")


ARABIC_LENGTH_FACTOR = 0.75   # our pick: Arabic says the same in fewer words


def length_range(spec: SectionSpec, language: str) -> tuple[int, int]:
    f = ARABIC_LENGTH_FACTOR if language == "ar" else 1.0
    return max(1, round(spec.min_words * f)), max(2, round(spec.max_words * f))


def word_count(text: str) -> int:
    return len(re.findall(r"\w+", text))


def arabic_ratio(text: str, ignore: list[str] | None = None) -> float:
    """Share of letters that are Arabic. Module titles are removed first, because a title written in
    English legitimately appears inside an Arabic document."""
    for phrase in ignore or []:
        text = re.sub(re.escape(phrase), " ", text, flags=re.I)
    letters = [c for c in text if c.isalpha()]
    return sum(1 for c in letters if _ARABIC.match(c)) / len(letters) if letters else 0.0


def validate_section(text: str, spec: SectionSpec, course: CourseInfo, language: Language) -> list[str]:
    """Returns a list of problems (empty = fine). The messages are fed back to the model on a retry."""
    errors: list[str] = []
    text = text.strip()
    if not text:
        return ["The section is empty."]
    lo, hi = length_range(spec, language)
    n = word_count(text)
    if n < lo:
        errors.append(f"Too short: {n} words, at least {lo} are required.")
    if n > hi:
        errors.append(f"Too long: {n} words, at most {hi} are allowed.")

    ratio = arabic_ratio(text, [m.title for m in course.modules])
    if language == "ar" and ratio < 0.4:
        errors.append("The section must be written in Arabic.")
    if language == "en" and ratio > 0.2:
        errors.append("The section must be written in English.")

    if _ACCREDITATION_CLAIM.search(text):
        errors.append("The text claims accreditation/certification/endorsement. Remove it; say 'aligned with' at most.")

    if spec.lists_modules:
        low = text.lower()
        missing = [m.title for m in course.modules if m.title.lower() not in low]
        if missing:
            errors.append(f"These module titles must appear exactly as written: {missing}.")

    if spec.min_items:
        items = len(_NUMBERED_ITEM.findall(text))
        if items < spec.min_items:
            errors.append(f"Found {items} numbered items, exactly {spec.min_items} are required "
                          f"(number them 1. 2. 3. ...).")
        if spec.needs_answers and len(_ANSWER.findall(text)) < spec.min_items:
            errors.append("Every question needs an 'Answer:' line.")
    return errors
