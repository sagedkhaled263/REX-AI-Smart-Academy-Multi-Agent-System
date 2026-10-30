"""Chat version of the Agent 4 request form. Same questions, same DocRequest + CourseInfo.
The conversation is run by src/intake/engine.py; this file only declares the questions.

Unlike Agent 3, the flow depends on runtime data (which Agent 3 curricula exist), so it is built per
session with `build_intake(records)`. The course can come from Agent 3's history or from pasted JSON.
Entering a course field by field stays a form-only feature."""
from __future__ import annotations

from pydantic import ValidationError

from src.agent4 import config
from src.agent4.adapters import course_from_agent3
from src.agent4.history import Agent3Record
from src.agent4.schemas import CourseInfo, DocRequest, ModuleInfo
from src.agent4.service import doc_type_options
from src.intake import engine as e

LANG_OPTIONS = (("en", "English"), ("ar", "العربية (Arabic)"))
LEVELS = {"Beginner", "Intermediate", "Advanced", "Not specified"}      # same list the form uses
MAX_JSON_CHARS = 60_000


def example_json() -> str:
    """A valid course file, so users know what to paste (also offered as a download by the UI)."""
    return CourseInfo(
        title="Example course", audience="Junior staff", total_hours=4, learning_outcomes=["Outcome 1"],
        modules=[ModuleInfo(title="Module 1", hours=4, topics=["Topic A"], practical_exercise="Exercise")],
    ).model_dump_json(indent=2)


def _parse_course_json(raw: str) -> CourseInfo:
    body = raw.strip()
    if body.startswith("```"):                                   # people paste code blocks
        body = body.strip("`").removeprefix("json").strip()
    if len(body) > MAX_JSON_CHARS:
        raise ValueError("That JSON is too long to paste. Use the form's upload option for large files.")
    try:
        return CourseInfo.model_validate_json(body)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, p['loc'])) or 'course'}: {p['msg']}" for p in exc.errors()[:3])
        raise ValueError(f"This is not a valid course: {problems}") from exc


def build_intake(records: list[Agent3Record]) -> e.Intake:
    by_id = {r.thread_id: r for r in records}
    doc_options = tuple((k, f"{n['en']} / {n['ar']}" + ("" if mvp else " (beta)")) for k, n, mvp in doc_type_options())
    source_options = (tuple([("agent3", "A curriculum from Agent 3 (current or earlier)")] if records else [])
                      + (("json", "Paste a course as JSON"),))
    pick_options = tuple((r.thread_id, r.label) for r in records)

    def build(answers: dict) -> tuple[CourseInfo, DocRequest]:
        if answers["course_source"] == "agent3":
            r = by_id[answers["course_pick"]]
            level = r.level if r.level in LEVELS else "Not specified"
            course = course_from_agent3(r.curriculum, level=level, industry=r.industry,
                                        country=r.country, framework=r.framework)
        else:
            course = answers["course_json"]
        request = DocRequest(doc_type=answers["doc_type"], audience=answers["audience"],
                             language=answers["language"], template_id=answers.get("template", config.TEMPLATES[0]),
                             extra_instructions=answers.get("extra_instructions"))
        return course, request

    intro = "Hi! I'll ask a few questions, then write the document section by section."
    if not records:
        intro += " (Agent 3 has no saved curriculum yet, so you can paste a course as JSON instead.)"
    return e.Intake(
        title="Educational Content", intro=intro, build=build,
        questions=[
            e.Question("doc_type", "Document type", "Which document type do you need?",
                       e.choice(list(doc_options)), options=doc_options),
            e.Question("course_source", "Course source", "Which course or curriculum should be used?",
                       e.choice(list(source_options)), options=source_options),
            e.Question("course_pick", "Curriculum", "Which Agent 3 curriculum?", e.choice(list(pick_options)),
                       options=pick_options, when=lambda a: a.get("course_source") == "agent3",
                       show=lambda v: by_id[v].label if v in by_id else "-"),
            e.Question("course_json", "Course", "Paste the course JSON.", _parse_course_json,
                       hint="Same format as the form's upload option. The page offers an example file to download.",
                       when=lambda a: a.get("course_source") == "json",
                       show=lambda v: f"{v.title} ({v.total_hours} h, {len(v.modules)} modules)"),
            e.Question("audience", "Reader audience", "Who is the intended audience of the document?",
                       e.text(3, 200), hint="For example: Prospective participants"),
            e.Question("language", "Language", "Which language should the document be in?",
                       e.choice(list(LANG_OPTIONS)), options=LANG_OPTIONS,
                       show=lambda v: dict(LANG_OPTIONS).get(v, str(v))),
            e.Question("template", "Template", "Which approved template?",
                       e.choice([(t, t) for t in config.TEMPLATES]), options=tuple((t, t) for t in config.TEMPLATES),
                       when=lambda a: len(config.TEMPLATES) > 1),
            e.Question("extra_instructions", "Extra instructions", "Any additional instructions?",
                       e.text(1, 1000), optional=True, hint="For example: keep it short, friendly tone"),
        ])