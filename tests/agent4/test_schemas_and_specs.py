import pytest
from pydantic import ValidationError

from src.agent4.adapters import course_from_agent3
from src.agent4.doc_types import CODE_KINDS, SPECS, get_spec
from src.agent4.schemas import CourseInfo, DocRequest
from tests.agent4.helpers import COURSE


def test_course_hours_must_add_up():
    data = COURSE.model_dump()
    data["total_hours"] = 25
    with pytest.raises(ValidationError, match="add up to 20"):
        CourseInfo(**data)


def test_request_rejects_bad_language_and_format():
    with pytest.raises(ValidationError):
        DocRequest(doc_type="x", audience="Managers", language="fr")
    with pytest.raises(ValidationError):
        DocRequest(doc_type="x", audience="Managers", output_format="docx")


def test_ten_document_types_and_at_least_three_mvp():
    assert len(SPECS) == 10 and sum(s.mvp for s in SPECS) >= 3
    with pytest.raises(ValueError, match="Unknown document type"):
        get_spec("nope")


def test_every_spec_is_complete_and_bilingual():
    for s in SPECS:
        assert s.name["en"] and s.name["ar"] and s.purpose
        keys = [x.key for x in s.sections]
        assert len(keys) == len(set(keys)), f"duplicate section keys in {s.key}"
        for x in s.sections:
            assert x.title["en"] and x.title["ar"]
            assert x.kind in CODE_KINDS | {"llm", "module_chapter"}
            if x.kind in ("llm", "module_chapter"):
                assert x.guidance and x.min_words < x.max_words
                assert set(x.chapter_prefix) == {"en", "ar"}


def test_adapter_copies_agent3_curriculum_and_sums_hours():
    from src.agent3.schemas import Assessment, Curriculum, Module
    cur = Curriculum(title="Course X", objectives=["o"], target_audience="Nurses", prerequisites=[],
                     learning_outcomes=["a"], modules=[Module(title="M1", hours=3, topics=["t"], practical_exercise="p",
                                                              covers_outcomes=[0], source_ids=["S1"]),
                                                       Module(title="M2", hours=4, topics=["t"], practical_exercise="p",
                                                              covers_outcomes=[0], source_ids=["S1"])],
                     assessments=[Assessment(name="Quiz", type="quiz", description="d")], capstone_project="cap")
    c = course_from_agent3(cur, level="Beginner", framework="ISTQB")
    assert c.total_hours == 7 and c.assessments == ["Quiz (quiz): d"] and c.framework == "ISTQB"
