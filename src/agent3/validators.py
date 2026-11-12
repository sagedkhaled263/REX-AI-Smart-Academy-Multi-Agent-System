"""Deterministic quality gates. The LLM proposes, this code disposes."""
import re

from .schemas import Curriculum, CurriculumRequest

# We never let generated text claim official accreditation.
_ACCREDITATION_CLAIM = re.compile(
    r"\b(officially\s+accredited|is\s+accredited|accredited\s+by|certified\s+by|endorsed\s+by)\b", re.I
)


def _all_text(cur: Curriculum) -> str:
    parts = [cur.title, cur.target_audience, cur.capstone_project, *cur.objectives,
             *cur.prerequisites, *cur.learning_outcomes]
    for m in cur.modules:
        parts += [m.title, m.practical_exercise, *m.topics]
    for a in cur.assessments:
        parts += [a.name, a.type, a.description]
    return "\n".join(parts)


def validate_curriculum(cur: Curriculum, req: CurriculumRequest, source_ids: set[str]) -> list[str]:
    """source_ids: ids of the web sources retrieved. Every module must cite at least one,
    and only ids that really exist."""
    errors: list[str] = []
    if not cur.modules:
        errors.append("The curriculum has no modules.")
    if not cur.assessments:
        errors.append("At least one assessment is required.")
    if not cur.capstone_project.strip():
        errors.append("A capstone project is required.")
    if not cur.learning_outcomes:
        errors.append("Learning outcomes are empty.")

    hours = sum(m.hours for m in cur.modules)
    if hours != req.total_hours:
        errors.append(f"Module hours add up to {hours}, but exactly {req.total_hours} were requested.")
    for m in cur.modules:
        if m.hours <= 0:
            errors.append(f"Module '{m.title}' has non-positive hours.")
        if not m.topics:
            errors.append(f"Module '{m.title}' has no topics.")

    n = len(cur.learning_outcomes)
    covered = {i for m in cur.modules for i in m.covers_outcomes}
    for i in sorted(covered):
        if not 0 <= i < n:
            errors.append(f"covers_outcomes contains index {i}, but there are only {n} learning outcomes (0-{n - 1}).")
    for i, outcome in enumerate(cur.learning_outcomes):
        if i not in covered:
            errors.append(f"Learning outcome {i} ('{outcome}') is not covered by any module.")

    for m in cur.modules:
        if not m.source_ids:
            errors.append(f"Module '{m.title}' cites no web source. Base every module on the provided sources.")
        for sid in m.source_ids:
            if sid not in source_ids:
                errors.append(f"Module '{m.title}' cites unknown source id '{sid}'. Valid ids: {sorted(source_ids)}.")

    if _ACCREDITATION_CLAIM.search(_all_text(cur)):
        errors.append("The text claims accreditation/certification/endorsement. Remove it: "
                      "only propose alignment, never claim official accreditation.")
    return errors