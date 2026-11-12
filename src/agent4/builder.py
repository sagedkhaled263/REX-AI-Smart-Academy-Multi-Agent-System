"""Builds (or partly rebuilds) a Document from a DocTypeSpec. Plain code, no LangGraph:
easy to test with a fake writer."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from . import config
from .deterministic import render_code_section
from .doc_types import CODE_KINDS, DocTypeSpec, SectionSpec
from .schemas import CourseInfo, DocRequest, Document, ModuleInfo, Section
from .textfix import normalize_text
from .validators import validate_section


@dataclass
class WriterInput:
    """Everything the model needs to write ONE section."""
    doc_name: str
    purpose: str
    audience: str
    language: str
    heading: str
    spec: SectionSpec
    course: CourseInfo
    module: ModuleInfo | None
    other_headings: list[str]
    extra_instructions: str | None
    current_text: str | None
    feedback: str | None
    errors: list[str]


Writer = Callable[[WriterInput], str]


@dataclass
class Planned:
    heading: str
    spec: SectionSpec
    module: ModuleInfo | None


def plan_sections(spec: DocTypeSpec, course: CourseInfo, language: str) -> list[Planned]:
    """Expand the template: a 'module_chapter' section becomes one section per module."""
    out: list[Planned] = []
    for s in spec.sections:
        if s.kind == "module_chapter":
            prefix = s.chapter_prefix[language]
            for i, m in enumerate(course.modules, 1):
                out.append(Planned(f"{prefix} {i}: {m.title}", s, m))
        else:
            out.append(Planned(s.title[language], s, None))
    return out


_MISSING_SPACE = re.compile(r"([,;\u060c])(?=[^\W\d_])")     # "levels,and" -> "levels, and"


def clean_model_text(text: str, heading: str) -> str:
    """Remove things models add that we do not want: code fences around the whole answer, a repeated
    heading, odd Unicode hyphens/spaces (some fonts lack them) and a missing space after a comma."""
    text = _MISSING_SPACE.sub(r"\1 ", normalize_text(text).strip())
    m = re.fullmatch(r"```(?:markdown|md)?\s*\n(.*?)\n```", text, flags=re.S)
    if m:
        text = m.group(1).strip()
    lines = text.splitlines()
    if len(lines) > 1 and lines[0].lstrip().startswith("#"):
        text = "\n".join(lines[1:]).strip()
    return text


def _is_llm(p: Planned) -> bool:
    return p.spec.kind not in CODE_KINDS


def build_document(spec: DocTypeSpec, course: CourseInfo, req: DocRequest, writer: Writer, *,
                   existing: Document | None = None, only: set[int] | None = None,
                   feedback: str | None = None, max_attempts: int = config.MAX_SECTION_ATTEMPTS) -> Document:
    """only=None builds everything; only={2,3} rewrites just those sections and keeps the rest
    (including the reviewer's edits). A failing section never aborts the run: it is kept with its
    warnings so the reviewer can fix or regenerate it."""
    planned = plan_sections(spec, course, req.language)
    old = existing.sections if existing and len(existing.sections) == len(planned) else None
    headings = [p.heading for p in planned]
    sections: list[Section] = []
    for i, p in enumerate(planned):
        if not _is_llm(p):
            sections.append(Section(key=p.spec.key, heading=p.heading, origin="code",
                                    body=render_code_section(p.spec.kind, course, req.language)))
            continue
        if old is not None and only is not None and i not in only:
            sections.append(old[i])
            continue
        current = old[i].body if old else None
        errors: list[str] = []
        text = ""
        for _ in range(max_attempts):
            try:
                text = clean_model_text(writer(WriterInput(
                    doc_name=spec.name[req.language], purpose=spec.purpose, audience=req.audience,
                    language=req.language, heading=p.heading, spec=p.spec, course=course, module=p.module,
                    other_headings=[h for j, h in enumerate(headings) if j != i],
                    extra_instructions=req.extra_instructions, current_text=current,
                    feedback=feedback, errors=errors)), p.heading)
            except Exception as exc:  # API down, rate limit exhausted...
                errors = [f"Generation failed: {exc}"]
                text = ""
                break                    # do not hammer a failing API
            errors = validate_section(text, p.spec, course, req.language)
            if not errors:
                break
        sections.append(Section(key=p.spec.key, heading=p.heading, body=text, origin="llm", warnings=errors))
    return Document(title=f"{spec.name[req.language]}: {course.title}", type_name=spec.name[req.language],
                    course_title=course.title, doc_type=spec.key,
                    language=req.language, sections=sections)


def revalidate(doc: Document, spec: DocTypeSpec, course: CourseInfo) -> Document:
    """After the reviewer edited text: rebuild code sections from the course data (they cannot be
    edited by hand) and re-check every other section."""
    planned = plan_sections(spec, course, doc.language)
    if len(planned) != len(doc.sections):
        raise ValueError("The document no longer matches its template.")
    fixed: list[Section] = []
    for p, s in zip(planned, doc.sections):
        if not _is_llm(p):
            fixed.append(Section(key=p.spec.key, heading=p.heading, origin="code",
                                 body=render_code_section(p.spec.kind, course, doc.language)))
        else:
            fixed.append(Section(key=p.spec.key, heading=p.heading, origin=s.origin, body=s.body,
                                 warnings=validate_section(s.body, p.spec, course, doc.language)))
    return doc.model_copy(update={"sections": fixed})
