"""Builds two real Agent 3 runs (fake LLM/search) in a temporary SQLite file and reads them back.
Self-contained: uses only src/ code, not Agent 3's test helpers."""
import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver

from src.agent3.alignment import Judgement, Requirement, build_report
from src.agent3.graph import build_graph
from src.agent3.schemas import (AlignmentStatus, Assessment, Curriculum, CurriculumRequest, Module,
                                SkillLevel, SourceRef)
from src.agent3.service import Agent3Service
from src.agent4.history import list_agent3_history

REQ = CurriculumRequest(course_title="Intro to Testing", target_audience="Junior QA", skill_level=SkillLevel.BEGINNER,
                        learning_outcomes=["Write test cases", "Report defects"], total_hours=20,
                        framework="ISTQB Foundation Level")
FW_TEXT = "The syllabus covers Test Design Techniques including equivalence partitioning and boundary value analysis."
SOURCES = [SourceRef(id="S1", kind="topic", title="Source 1", url="https://site1.org/p", snippet="x", retrieved_at="2026-10-20"),
           SourceRef(id="S2", kind="framework", title="Source 2", url="https://site2.org/p", snippet=FW_TEXT, retrieved_at="2026-10-20")]


def curriculum(title: str) -> Curriculum:
    return Curriculum(
        title=title, objectives=["o"], target_audience="Junior QA", prerequisites=["None"],
        learning_outcomes=REQ.learning_outcomes,
        modules=[Module(title="M1", hours=10, topics=["t"], practical_exercise="lab", covers_outcomes=[0], source_ids=["S1"]),
                 Module(title="M2", hours=10, topics=["t"], practical_exercise="lab", covers_outcomes=[1], source_ids=["S2"])],
        assessments=[Assessment(name="Quiz", type="quiz", description="d")], capstone_project="cap")


def agent3_service(db, title: str) -> Agent3Service:
    reqs = [Requirement(text="A", source_id="S2", quote="q" * 12)]
    judgements = [Judgement(index=0, status=AlignmentStatus.COVERED, evidence="M1", note="n")]
    graph = build_graph(
        research=lambda req, fb, existing: SOURCES,
        generate=lambda req, srcs, errors, fb, prev: curriculum(title),
        extract=lambda framework, srcs: reqs,
        align=lambda c, f, r: build_report(f, r, judgements, c),
        export=lambda c, a, r, s: "/tmp/x.pdf",
        checkpointer=SqliteSaver(sqlite3.connect(db, check_same_thread=False)))
    return Agent3Service(graph)


def test_lists_earlier_agent3_curricula_newest_first_with_status(tmp_path):
    db = tmp_path / "a3.sqlite"
    svc = agent3_service(db, "First course")
    first = svc.start(REQ)
    svc.review(first.thread_id, approve=True)
    second = agent3_service(db, "Second course").start(REQ)          # still waiting for review

    recs = list_agent3_history(db)
    assert [r.title for r in recs] == ["Second course", "First course"]
    assert [r.status for r in recs] == ["in_review", "approved"]
    assert recs[1].thread_id == first.thread_id and second.thread_id == recs[0].thread_id
    course = recs[1].to_course()
    assert course.title == "First course" and course.total_hours == 20 and course.level == "Beginner"
    assert course.framework == "ISTQB Foundation Level"


def test_missing_or_empty_database_gives_an_empty_list(tmp_path):
    assert list_agent3_history(tmp_path / "nope.sqlite") == []
    bad = tmp_path / "bad.sqlite"
    bad.write_bytes(b"not a database")
    assert list_agent3_history(bad) == []
