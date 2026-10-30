import subprocess

from src.agent3.alignment import Judgement, Requirement, build_report
from src.agent3.pdf_export import export_pdf
from src.agent3.schemas import AlignmentStatus, SourceRef
from tests.agent3.helpers import REQ, make_cur, src


def test_pdf_export(tmp_path):
    reqs = [Requirement(text="A", source_id="S2", quote="q" * 12)]
    rep = build_report("FW", reqs, [Judgement(index=0, status=AlignmentStatus.COVERED, evidence="M1", note="ok <b>")],
                       make_cur())
    srcs = [src(1, text="a", url="https://example.org/a"), src(2, "framework", url="https://example.org/b"),
            SourceRef(id="S3", kind="topic", title="Uncited", url="https://example.org/c", snippet="z",
                      retrieved_at="2026-10-20")]
    path = export_pdf(make_cur(), rep, REQ, srcs, approved=False, out_dir=tmp_path)
    text = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
    assert "Intro to Testing" in text and "DRAFT" in text and "Coverage score" in text
    assert "<b>" in text  # model text is escaped, not interpreted as HTML
    assert "Source 1" in text and "Source 2" in text and "Uncited" not in text  # only cited sources
    
def _report():
    reqs = [Requirement(text="Test design | techniques", source_id="S2", quote="q" * 12)]
    return build_report("FW", reqs, [Judgement(index=0, status=AlignmentStatus.COVERED, evidence="M1",
                                               note="uses *stars* and _underscores_")], make_cur())


def test_curriculum_uses_the_agent4_template_and_keeps_every_section(tmp_path):
    from pathlib import Path
    path = export_pdf(make_cur(), _report(), REQ, [src(1), src(2, "framework")], approved=True, out_dir=tmp_path)
    text = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
    assert Path(path).name.startswith("curriculum_en_") and not path.endswith("_DRAFT.pdf")
    assert "ANDALUSIA ACADEMY" in text and "Curriculum and Accreditation Alignment" in text    # Agent 4 cover
    for heading in ["Course overview", "Course objectives", "Prerequisites", "Learning outcomes", "Modules",
                    "Assessments", "Capstone project", "Accreditation-alignment report", "References (web research)"]:
        assert heading in text
    assert "DRAFT" not in text and "Page 1 of" in text


def test_special_characters_in_model_text_are_shown_literally(tmp_path):
    path = export_pdf(make_cur(), _report(), REQ, [src(2, "framework")], approved=False, out_dir=tmp_path)
    text = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
    assert "Test design | techniques" in text           # a pipe must not split the table cell
    assert "*stars*" in text and "_underscores_" in text


def test_document_conversion_marks_every_section_as_code_written():
    from src.agent3.pdf_export import to_document
    doc = to_document(make_cur(), _report(), REQ, [src(2, "framework")])
    assert doc.doc_type == "curriculum" and doc.course_title == "Intro to Testing"
    assert len(doc.sections) == 9 and {s.origin for s in doc.sections} == {"code"}