from types import SimpleNamespace

import pytest

from src.agent3.schemas import Curriculum, Module
from src.agent5 import courses
from src.agent5.courses import CourseError


def curriculum(title="Medical Coding", hours=(10, 20)) -> Curriculum:
    return Curriculum(
        title=title, objectives=["o"], target_audience="Nurses", prerequisites=[],
        learning_outcomes=["Assign codes", "Read a chart"], assessments=[], capstone_project="Code a chart",
        modules=[Module(title=f"Module {i}", hours=h, topics=["t"], practical_exercise="lab",
                        covers_outcomes=[0], source_ids=[]) for i, h in enumerate(hours, 1)])


def record(thread_id="t1", status="approved", title="Medical Coding", hours=(10, 20), level="Beginner",
           framework="AHIMA", saved_at="2026-10-30T09:00:00"):
    return SimpleNamespace(thread_id=thread_id, status=status, curriculum=curriculum(title, hours), level=level,
                           framework=framework, saved_at=saved_at)


RECORDS = [record("t3", "in_review", "Draft Course"), record("t2", "approved", "Newest", saved_at="2026-10-29T10:00:00"),
           record("t1", "approved", "Older", framework=None, saved_at="2026-10-01T08:00:00"),
           record("t0", "draft", "Scratch")]


def listing():
    return RECORDS


def test_only_approved_courses_are_offered_newest_first():
    got = courses.approved_courses(listing)
    assert [c.course_id for c in got] == ["t2", "t1"] and all(c.approved for c in got)


def test_facts_are_copied_from_the_curriculum():
    facts = courses.get_course("t2", listing)
    assert facts.title == "Newest" and facts.total_hours == 30 and facts.level == "Beginner"
    assert facts.module_titles == ["Module 1", "Module 2"] and facts.outcomes == ["Assign codes", "Read a chart"]
    assert facts.capstone == "Code a chart" and facts.framework == "AHIMA" and facts.audience == "Nurses"
    assert courses.get_course("t1", listing).framework is None


def test_unapproved_and_unknown_courses_are_refused_with_a_reason():
    with pytest.raises(CourseError, match="not approved in Agent 3 yet"):
        courses.get_course("t3", listing)
    with pytest.raises(CourseError, match="not found"):
        courses.get_course("nope", listing)


def test_course_without_hours_is_skipped_not_fatal():
    recs = [record("a", hours=(0,)), record("b")]
    assert [c.course_id for c in courses.approved_courses(lambda: recs)] == ["b"]
    assert [i for i, _ in courses.course_options(lambda: recs)] == ["b"]
    with pytest.raises(CourseError, match="no training hours"):
        courses.get_course("a", lambda: recs)


def test_options_have_readable_labels():
    assert courses.course_options(listing) == [("t2", "Newest | Beginner | 2026-10-29"),
                                               ("t1", "Older | Beginner | 2026-10-01")]


def test_no_saved_curricula_gives_empty_lists():
    assert courses.approved_courses(lambda: []) == [] and courses.course_options(lambda: []) == []
    with pytest.raises(CourseError, match="not found"):
        courses.get_course("t1", lambda: [])