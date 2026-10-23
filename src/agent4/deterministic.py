"""Sections built directly from the course data, with no LLM. Hours, module titles and outcomes
in the documents are therefore always exactly the approved ones."""
from __future__ import annotations

from .schemas import CourseInfo

LABELS = {
    "en": {"title": "Course title", "audience": "Target audience", "level": "Level", "hours": "Total hours",
           "industry": "Industry", "country": "Country", "framework": "Aligned with framework",
           "no": "#", "module": "Module", "hrs": "Hours", "topics": "Topics", "tbc": "[To be confirmed]",
           "item": "Item", "detail": "Details"},
    "ar": {"title": "عنوان الدورة", "audience": "الفئة المستهدفة", "level": "المستوى", "hours": "إجمالي الساعات",
           "industry": "المجال", "country": "الدولة", "framework": "متوافق مع الإطار",
           "no": "#", "module": "الوحدة", "hrs": "الساعات", "topics": "المواضيع", "tbc": "[يُحدد لاحقًا]",
           "item": "البند", "detail": "التفاصيل"},
}
LEVELS_AR = {"beginner": "مبتدئ", "intermediate": "متوسط", "advanced": "متقدم"}


def _cell(text: object) -> str:
    """Make a value safe inside a Markdown table cell."""
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def _bullets(items: list[str], numbered: bool, lang: str) -> str:
    if not items:
        return LABELS[lang]["tbc"]
    return "\n".join(f"{i}. {x.strip()}" if numbered else f"- {x.strip()}" for i, x in enumerate(items, 1))


def render_code_section(kind: str, course: CourseInfo, lang: str) -> str:
    L = LABELS[lang]
    if kind == "facts":
        level = LEVELS_AR.get(course.level.lower(), course.level) if lang == "ar" else course.level
        rows = [(L["title"], course.title), (L["audience"], course.audience), (L["level"], level),
                (L["hours"], course.total_hours)]
        for label, value in ((L["industry"], course.industry), (L["country"], course.country),
                             (L["framework"], course.framework)):
            if value:
                rows.append((label, value))
        return f"| {L['item']} | {L['detail']} |\n|---|---|\n" + "\n".join(f"| **{_cell(a)}** | {_cell(b)} |" for a, b in rows)
    if kind == "objectives":
        return _bullets(course.objectives, False, lang)
    if kind == "outcomes":
        return _bullets(course.learning_outcomes, True, lang)
    if kind == "prerequisites":
        return _bullets(course.prerequisites, False, lang)
    if kind == "assessments":
        return _bullets(course.assessments, False, lang)
    if kind == "capstone":
        return course.capstone.strip() or L["tbc"]
    if kind == "modules_table":
        head = f"| {L['no']} | {L['module']} | {L['hrs']} | {L['topics']} |\n|---|---|---|---|\n"
        return head + "\n".join(
            f"| {i} | {_cell(m.title)} | {m.hours} | {_cell('; '.join(t.strip().rstrip('.;،') for t in m.topics))} |"
            for i, m in enumerate(course.modules, 1))
    raise ValueError(f"Unknown code section kind '{kind}'")
