"""Shared test data."""
from src.agent3.schemas import (Assessment, Curriculum, CurriculumRequest, Module, SkillLevel,
                                SourceRef)

REQ = CurriculumRequest(course_title="Intro to Testing", target_audience="Junior QA",
                        skill_level=SkillLevel.BEGINNER, learning_outcomes=["Write test cases", "Report defects"],
                        total_hours=20, framework="ISTQB Foundation Level")
IDS = {"S1", "S2"}
FW_TEXT = "The syllabus covers Test Design Techniques including equivalence partitioning and boundary value analysis."


def src(i, kind="topic", text="x", url=None):
    return SourceRef(id=f"S{i}", kind=kind, title=f"Source {i}", url=url or f"https://site{i}.org/p",
                     snippet=text, retrieved_at="2026-10-20")


def make_cur(h1=10, h2=10, **kw) -> Curriculum:
    data = dict(
        title="Intro to Testing", objectives=["o"], target_audience="Junior QA", prerequisites=["None"],
        learning_outcomes=REQ.learning_outcomes,
        modules=[Module(title="M1", hours=h1, topics=["t"], practical_exercise="lab", covers_outcomes=[0], source_ids=["S1"]),
                 Module(title="M2", hours=h2, topics=["t"], practical_exercise="lab", covers_outcomes=[1], source_ids=["S2"])],
        assessments=[Assessment(name="Quiz", type="quiz", description="d")], capstone_project="cap")
    data.update(kw)
    return Curriculum(**data)