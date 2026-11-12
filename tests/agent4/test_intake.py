import pytest

from src.agent3.schemas import Curriculum, Module
from src.agent4 import intake as a4
from src.agent4.history import Agent3Record
from src.agent4.schemas import CourseInfo, DocRequest
from tests.agent4.helpers import COURSE


def record(thread_id="t1", title="Medical Coding", level="Beginner") -> Agent3Record:
    cur = Curriculum(title=title, objectives=["o"], target_audience="Nurses", prerequisites=[],
                     learning_outcomes=["Assign codes"], capstone_project="Code a chart", assessments=[],
                     modules=[Module(title="Basics", hours=10, topics=["ICD"], practical_exercise="Drill",
                                     covers_outcomes=[0], source_ids=[])])
    return Agent3Record(thread_id=thread_id, title=title, status="approved", saved_at="2026-10-30T09:00:00",
                        curriculum=cur, level=level, industry="Healthcare", country="Egypt", framework="AHIMA")


def run(it, *messages):
    state, _ = it.start()
    for m in messages:
        it.reply(state, m)
    return state


def test_agent3_history_path_builds_course_and_request():
    it = a4.build_intake([record("t1"), record("t2", "Other")])
    state = run(it, "1", "1", "1", "Prospective participants", "2", "skip")
    assert it.reply(state, "yes") == ["Great. Starting now."]
    course, request = state.result
    assert course.title == "Medical Coding" and course.level == "Beginner" and course.total_hours == 10
    assert course.framework == "AHIMA" and course.country == "Egypt"
    assert request == DocRequest(doc_type=request.doc_type, audience="Prospective participants",
                                 language="ar", template_id="andalusia_default", extra_instructions=None)


def test_second_record_can_be_picked():
    it = a4.build_intake([record("t1"), record("t2", "Other")])
    state = run(it, "1", "1", "2", "Readers", "1", "Keep it short")
    it.reply(state, "yes")
    assert state.result[0].title == "Other" and state.result[1].extra_instructions == "Keep it short"


def test_pasted_json_path():
    it = a4.build_intake([record()])
    state = run(it, "1", "2", "```json\n" + COURSE.model_dump_json(indent=2) + "\n```", "Readers", "1", "skip")
    it.reply(state, "yes")
    assert state.result[0] == COURSE


def test_bad_json_is_explained_and_asked_again():
    it = a4.build_intake([])
    state, _ = it.start()
    it.reply(state, "1")                                     # doc type; only the JSON source exists
    assert state.phase == "asking"
    it.reply(state, "1")
    assert it.current(state).key == "course_json"
    assert "not a valid course" in it.reply(state, "{not json")[0]
    bad = CourseInfo.model_validate_json(a4.example_json()).model_copy(update={"total_hours": 9}).model_dump_json()
    assert "Module hours add up" in it.reply(state, bad)[0]
    assert it.current(state).key == "course_json"


def test_without_agent3_records_only_json_is_offered():
    it = a4.build_intake([])
    state, first = it.start()
    assert "no saved curriculum" in first[0]
    out = it.reply(state, "1")[0]
    assert "Paste a course as JSON" in out and "Agent 3" not in out


def test_example_json_is_valid():
    assert CourseInfo.model_validate_json(a4.example_json()).title == "Example course"


def test_unknown_level_falls_back_like_the_form():
    it = a4.build_intake([record(level="Expert")])
    state = run(it, "1", "1", "1", "Readers", "1", "skip")
    it.reply(state, "yes")
    assert state.result[0].level == "Not specified"