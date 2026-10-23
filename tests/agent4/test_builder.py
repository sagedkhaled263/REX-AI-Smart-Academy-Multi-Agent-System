from src.agent4.builder import build_document, clean_model_text, plan_sections, revalidate
from src.agent4.doc_types import get_spec
from tests.agent4.helpers import COURSE, RecordingWriter, fake_text, req


def build(doc_type="participant_guide", lang="en", writer=None, **kw):
    spec = get_spec(doc_type)
    return spec, build_document(spec, COURSE, req(doc_type, lang), writer or RecordingWriter(), **kw)


def test_module_chapters_expand_one_per_module():
    planned = plan_sections(get_spec("participant_guide"), COURSE, "en")
    assert [p.heading for p in planned if p.module] == ["Module 1: Foundations of Testing", "Module 2: Test Design Techniques"]
    ar = plan_sections(get_spec("participant_guide"), COURSE, "ar")
    assert ar[2].heading.startswith("الوحدة 1")


def test_code_sections_come_from_the_data_and_llm_sections_from_the_writer():
    w = RecordingWriter()
    _, doc = build(writer=w)
    by = {s.key: s for s in doc.sections}
    assert by["outcomes"].origin == "code" and "1. Write test cases" in by["outcomes"].body
    assert by["welcome"].origin == "llm" and not any(s.warnings for s in doc.sections)
    assert len(w.calls) == 2 + 3 and w.calls[0].other_headings  # welcome, 2 chapters, assessment, tips


def test_curriculum_pdf_needs_no_llm_at_all():
    w = RecordingWriter()
    _, doc = build("curriculum_pdf", writer=w)
    assert w.calls == [] and all(s.origin == "code" for s in doc.sections)
    table = next(s for s in doc.sections if s.key == "content").body
    assert "| 1 | Foundations of Testing | 8 |" in table and "| 2 | Test Design Techniques | 12 |" in table


def test_arabic_labels_in_code_sections():
    _, doc = build("curriculum_pdf", "ar")
    glance = doc.sections[0].body
    assert "عنوان الدورة" in glance and "مبتدئ" in glance


def test_retry_gets_the_validation_errors():
    seen = []

    def writer(w):
        seen.append(list(w.errors))
        return "too short" if len(seen) == 1 else fake_text(w)

    _, doc = build("course_description", writer=RecordingWriter(writer))
    assert seen[0] == [] and any("Too short" in e for e in seen[1])
    assert not any(s.warnings for s in doc.sections)


def test_section_that_never_passes_is_kept_with_warnings():
    _, doc = build("course_description", writer=RecordingWriter(lambda w: "x"), max_attempts=2)
    llm_sections = [s for s in doc.sections if s.origin == "llm"]
    assert llm_sections and all(s.warnings for s in llm_sections)


def test_api_failure_is_recorded_per_section_and_does_not_abort():
    def writer(w):
        if w.heading.startswith("Module 2"):
            raise RuntimeError("rate limit exhausted")
        return fake_text(w)

    _, doc = build(writer=RecordingWriter(writer))
    bad = [s for s in doc.sections if s.warnings]
    assert [s.heading for s in bad] == ["Module 2: Test Design Techniques"]
    assert bad[0].warnings[0].startswith("Generation failed")


def test_regenerate_only_selected_sections_keeps_the_rest():
    spec, first = build(writer=RecordingWriter(lambda w: fake_text(w) + " FIRST"))
    edited = first.model_copy(deep=True)
    edited.sections[0].body = edited.sections[0].body + " MY EDIT"
    w2 = RecordingWriter(lambda w: fake_text(w) + " SECOND")
    again = build_document(spec, COURSE, req("participant_guide"), w2, existing=edited, only={3}, feedback="more detail")
    assert len(w2.calls) == 1 and w2.calls[0].heading == "Module 2: Test Design Techniques"
    assert w2.calls[0].feedback == "more detail" and "FIRST" in w2.calls[0].current_text
    assert "MY EDIT" in again.sections[0].body and "SECOND" in again.sections[3].body and "FIRST" in again.sections[4].body


def test_clean_model_text_strips_fences_and_repeated_heading():
    assert clean_model_text("```markdown\n## Overview\nHello there\n```", "Overview") == "Hello there"
    assert clean_model_text("# Overview\nBody", "Overview") == "Body"
    assert clean_model_text("### Sub\nonly line is a heading?", "X").startswith("only") is True


def test_revalidate_restores_code_sections_and_rechecks_text():
    spec, doc = build("course_description")
    tampered = doc.model_copy(deep=True)
    tampered.sections[0].body = "| fake | table |"          # a code section edited by hand
    tampered.sections[1].body = "short"                       # an llm section edited into something invalid
    fixed = revalidate(tampered, spec, COURSE)
    assert "Software Testing Fundamentals" in fixed.sections[0].body and fixed.sections[0].origin == "code"
    assert fixed.sections[1].warnings
    
def test_clean_model_text_fixes_odd_hyphens_and_missing_comma_space():
    assert clean_model_text("a 10\u2011hour course, levels,and more; 1,000 items", "X") == "a 10-hour course, levels, and more; 1,000 items"
    
def test_topics_are_joined_without_doubled_punctuation():
    from src.agent4.deterministic import render_code_section
    from src.agent4.schemas import ModuleInfo
    c = COURSE.model_copy(update={"modules": [ModuleInfo(title="M", hours=20, topics=["First topic.", "Second topic;"])]})
    assert "First topic; Second topic |" in render_code_section("modules_table", c, "en")