"""Curriculum -> PDF, using the SAME document template as Agent 4 (cover, logo, colours, footer, DRAFT
header, table styling). The curriculum is converted into an Agent 4 `Document` made of Markdown sections,
and Agent 4's renderer prints it. One template means one place to change the academy's look.

Model text is untrusted: every value is escaped before it goes into Markdown, and Agent 4's renderer
disables raw HTML on top of that."""
from __future__ import annotations

import re
from pathlib import Path

from . import config
from .schemas import AlignmentReport, Curriculum, CurriculumRequest, SourceRef

DOC_TYPE = "curriculum"
TYPE_NAME = "Curriculum and Accreditation Alignment"

_MD_SPECIAL = re.compile(r"([\\`*_\[\]|<>#])")


def _esc(value: object) -> str:
    """One line of plain text that Markdown will show literally (no formatting, no table-breaking pipes)."""
    return _MD_SPECIAL.sub(r"\\\1", " ".join(str(value).split()))


def _table(header: list[str], rows: list[list[object]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(_esc(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _bullets(items: list[str], empty: str = "None") -> str:
    return "\n".join(f"- {_esc(i)}" for i in items) or empty


def _alignment_body(alignment: AlignmentReport) -> str:
    if not alignment.items:
        body = _esc(alignment.summary_note or "No framework alignment was requested.")
    else:
        rows = [[f'{i.requirement} (source [{i.source}]: "{i.quote}")', i.status.value, i.evidence or "-", i.note]
                for i in alignment.items]
        body = (f"Framework: **{_esc(alignment.framework)}** | Coverage score: **{alignment.coverage_percent}%** "
                "(covered = 1, partial = 0.5, missing = 0)\n\n"
                + _table(["Requirement", "Status", "Evidence (module)", "Note"], rows))
    return body + f"\n\n> {_esc(alignment.disclaimer)}"


def to_document(cur: Curriculum, alignment: AlignmentReport, req: CurriculumRequest, refs: list[SourceRef]):
    """The curriculum as an Agent 4 Document. Every section is data written by code, so origin='code'."""
    from src.agent4.schemas import Document, Section      # lazy: keeps the two agents loosely coupled

    facts = _table(["Item", "Detail"], [
        ["Target audience", cur.target_audience], ["Skill level", req.skill_level.value],
        ["Total training hours", req.total_hours], ["Industry / country", f"{req.industry or '-'} / {req.country or '-'}"],
        ["Framework considered", req.framework or "None selected"]])
    modules = _table(["#", "Module", "Hours", "Topics", "Practical exercise", "Sources"],
                     [[n, m.title, m.hours, "; ".join(m.topics), m.practical_exercise, ", ".join(m.source_ids)]
                      for n, m in enumerate(cur.modules, 1)])
    assessments = (_table(["Name", "Type", "Description"], [[a.name, a.type, a.description] for a in cur.assessments])
                   if cur.assessments else "None")
    references = "\n".join(f"{n}. [{_esc(s.id)}] {_esc(s.title)}. {_esc(s.url)} (retrieved {_esc(s.retrieved_at)})"
                           for n, s in enumerate(refs, 1)) or "No web sources were used."
    outcomes = "\n".join(f"{n}. {_esc(o)}" for n, o in enumerate(cur.learning_outcomes, 1))
    parts = [("overview", "Course overview", facts), ("objectives", "Course objectives", _bullets(cur.objectives)),
             ("prerequisites", "Prerequisites", _bullets(cur.prerequisites)),
             ("outcomes", "Learning outcomes", outcomes), ("modules", "Modules", modules),
             ("assessments", "Assessments", assessments), ("capstone", "Capstone project", _esc(cur.capstone_project)),
             ("alignment", "Accreditation-alignment report", _alignment_body(alignment)),
             ("references", "References (web research)", references)]
    return Document(title=f"Curriculum: {cur.title}", type_name=TYPE_NAME, course_title=cur.title,
                    doc_type=DOC_TYPE, language="en",
                    sections=[Section(key=k, heading=h, body=b, origin="code") for k, h, b in parts])


def export_pdf(cur: Curriculum, alignment: AlignmentReport, req: CurriculumRequest,
               sources: list[SourceRef], approved: bool, out_dir: Path = config.OUTPUT_DIR) -> str:
    from src.agent4 import render      # lazy: imports WeasyPrint's module chain only when a PDF is made

    cited = {sid for m in cur.modules for sid in m.source_ids} | {i.source for i in alignment.items}
    refs = [s for s in sources if s.id in cited]  # only what the document actually relies on
    return render.export_pdf(to_document(cur, alignment, req, refs), approved=approved, out_dir=out_dir)