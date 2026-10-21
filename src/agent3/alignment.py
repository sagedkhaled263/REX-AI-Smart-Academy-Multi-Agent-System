"""Alignment = (1) extract the framework's requirements from web sources, verified word-for-word,
then (2) judge the curriculum against them. Code guards both steps; the LLM never decides what
counts as evidence and never computes the score."""
from __future__ import annotations

import re

from pydantic import BaseModel

from . import config
from .schemas import AlignmentItem, AlignmentReport, AlignmentStatus, Curriculum, SourceRef


class Requirement(BaseModel):
    text: str        # short label, e.g. "Test design techniques"
    source_id: str   # which web source it came from
    quote: str       # verbatim text from that source that supports it


class RequirementList(BaseModel):
    requirements: list[Requirement]


class Judgement(BaseModel):
    index: int                 # which requirement (0-based) this judges
    status: AlignmentStatus
    evidence: str | None       # exact module title
    note: str


class JudgementList(BaseModel):
    judgements: list[Judgement]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def verify_requirements(candidates: list[Requirement], sources: list[SourceRef]) -> list[Requirement]:
    """Keep a requirement only if its quote really appears in the framework source it cites.
    This stops the model from inventing 'requirements' of a standard."""
    by_id = {s.id: s for s in sources if s.kind == "framework"}
    kept: list[Requirement] = []
    seen: set[str] = set()
    for c in candidates:
        src = by_id.get(c.source_id)
        quote = _norm(c.quote)
        if not src or len(quote) < 10 or quote not in _norm(src.snippet) or _norm(c.text) in seen:
            continue
        seen.add(_norm(c.text))
        kept.append(c)
    return kept[:config.MAX_REQUIREMENTS]


def build_report(framework: str | None, requirements: list[Requirement],
                 judgements: list[Judgement], cur: Curriculum) -> AlignmentReport:
    if not framework:
        return AlignmentReport(framework="none", items=[],
                               summary_note="No framework was selected, so no alignment was assessed.")
    if not requirements:
        return AlignmentReport(
            framework=framework, items=[],
            summary_note="No verifiable requirements for this framework were found in the web sources, "
                         "so no alignment was assessed.")
    titles = {m.title for m in cur.modules}
    by_index = {j.index: j for j in judgements}
    items: list[AlignmentItem] = []
    for i, req in enumerate(requirements):
        base = dict(requirement=req.text, source=req.source_id, quote=req.quote)
        j = by_index.get(i)
        if j is None:  # the model skipped it: never assume covered
            items.append(AlignmentItem(**base, status=AlignmentStatus.MISSING, evidence=None,
                                       note="Not assessed by the model."))
        elif j.status != AlignmentStatus.MISSING and j.evidence not in titles:
            # Claimed coverage but cited a module that does not exist: reject the claim.
            items.append(AlignmentItem(**base, status=AlignmentStatus.MISSING, evidence=None,
                                       note=f"Claim rejected: '{j.evidence}' is not a module of this curriculum."))
        else:
            items.append(AlignmentItem(**base, status=j.status, note=j.note,
                                       evidence=j.evidence if j.status != AlignmentStatus.MISSING else None))
    return AlignmentReport(framework=framework, items=items)