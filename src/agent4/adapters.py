"""Turn other agents' output into CourseInfo, so Agent 4 never depends on their internals."""
from __future__ import annotations

from .schemas import CourseInfo, ModuleInfo


def course_from_agent3(curriculum, level: str = "Not specified", industry: str | None = None,
                       country: str | None = None, framework: str | None = None) -> CourseInfo:
    """curriculum: an Agent 3 `Curriculum` (duck-typed: only its attributes are read)."""
    modules = [ModuleInfo(title=m.title, hours=m.hours, topics=list(m.topics),
                          practical_exercise=m.practical_exercise) for m in curriculum.modules]
    return CourseInfo(
        title=curriculum.title, audience=curriculum.target_audience, level=level,
        total_hours=sum(m.hours for m in modules), objectives=list(curriculum.objectives),
        prerequisites=list(curriculum.prerequisites), learning_outcomes=list(curriculum.learning_outcomes),
        modules=modules,
        assessments=[f"{a.name} ({a.type}): {a.description}" for a in curriculum.assessments],
        capstone=curriculum.capstone_project, industry=industry, country=country, framework=framework)
