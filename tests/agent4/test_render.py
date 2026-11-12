import subprocess

import pytest

from src.agent4 import render
from src.agent4.builder import build_document
from src.agent4.doc_types import get_spec
from tests.agent4.helpers import COURSE, RecordingWriter, req


def make_doc(doc_type="course_description", lang="en"):
    return build_document(get_spec(doc_type), COURSE, req(doc_type, lang), RecordingWriter())


def test_html_escapes_raw_html_and_blocks_javascript_links():
    html = render.md_to_html("<script>alert(1)</script> and [x](javascript:alert(1)) and <img src=x onerror=alert(1)>")
    assert "<script>" not in html and "<img" not in html and 'href="javascript' not in html


def test_markdown_tables_render_as_html_tables():
    assert "<table>" in render.md_to_html("| a | b |\n|---|---|\n| 1 | 2 |")


def test_rtl_for_arabic_and_ltr_for_english():
    assert 'dir="rtl"' in render.render_html(make_doc(lang="ar"), approved=True)
    assert 'dir="ltr"' in render.render_html(make_doc(lang="en"), approved=True)


def test_draft_marker_only_on_unapproved():
    assert "DRAFT" in render.render_html(make_doc(), approved=False)
    assert "DRAFT" not in render.render_html(make_doc(), approved=True)


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_pdf_is_written(tmp_path, lang):
    path = render.export_pdf(make_doc("participant_guide", lang), approved=False, out_dir=tmp_path)
    assert path.endswith("_DRAFT.pdf")
    info = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    assert "Pages:" in info
    if lang == "en":
        text = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
        assert "Participant Guide" in text and "Foundations of Testing" in text and "DRAFT" in text


def test_cover_separates_document_type_from_course_title():
    html = render.render_html(make_doc("course_description", "ar"), approved=True)
    assert "وصف الدورة" in html and "<bdi>Software Testing Fundamentals</bdi>" in html
    
def test_each_block_gets_its_own_direction_and_odd_hyphens_are_replaced():
    html = render.md_to_html("- Non\u2011technical staff.\n- موظف غير تقني.")
    assert '<li dir="ltr">Non-technical staff.</li>' in html and '<li dir="rtl">موظف غير تقني.</li>' in html
    assert "\u2011" not in html
