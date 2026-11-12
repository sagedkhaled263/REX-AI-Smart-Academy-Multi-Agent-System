import sqlite3

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from src.agent4.builder import build_document
from src.agent4.doc_types import get_spec
from src.agent4.graph import build_graph
from src.agent4.service import Agent4Service
from tests.agent4.helpers import COURSE, RecordingWriter, fake_text, req


def make_service(writer=None, saver=None, send=None):
    writer = writer or RecordingWriter()
    exported = []
    g = build_graph(
        generate=lambda course, r, existing, only, fb: build_document(get_spec(r.doc_type), course, r, writer,
                                                                      existing=existing, only=only, feedback=fb),
        export=lambda doc, approved: exported.append(approved) or "/tmp/x.pdf",
        checkpointer=saver or InMemorySaver())
    svc = Agent4Service(g, send_fn=send or (lambda *a: None))
    svc.writer, svc.exported = writer, exported
    return svc


def test_generate_review_approve():
    svc = make_service()
    r = svc.start(COURSE, req("course_description"))
    assert r.status == "in_review" and r.document and not r.errors
    r = svc.review(r.thread_id, r.document, approve=True)
    assert r.status == "approved" and r.pdf_path == "/tmp/x.pdf" and svc.exported == [True]


def test_edits_are_kept_and_marked_as_edited():
    svc = make_service()
    r = svc.start(COURSE, req("course_description"))
    doc = r.document.model_copy(deep=True)
    doc.sections[1].body = doc.sections[1].body + " My own sentence added by the reviewer."
    r = svc.review(r.thread_id, doc, approve=True)
    sec = r.document.sections[1]
    assert r.status == "approved" and sec.origin == "edited" and "My own sentence" in sec.body


def test_cannot_approve_a_document_that_fails_the_checks():
    svc = make_service()
    r = svc.start(COURSE, req("course_description"))
    doc = r.document.model_copy(deep=True)
    doc.sections[1].body = "This course is officially accredited by ISTQB " + doc.sections[1].body
    r = svc.review(r.thread_id, doc, approve=True)
    assert r.status == "in_review" and any("accreditation" in e for e in r.errors) and svc.exported == []
    fixed = r.document.model_copy(deep=True)
    fixed.sections[1].body = fake_text(svc.writer.calls[0])
    assert svc.review(r.thread_id, fixed, approve=True).status == "approved"


def test_code_sections_cannot_be_edited_by_hand():
    svc = make_service()
    r = svc.start(COURSE, req("course_description"))
    doc = r.document.model_copy(deep=True)
    doc.sections[0].body = "| **Total hours** | 999 |"
    r = svc.review(r.thread_id, doc, approve=True)
    assert "999" not in r.document.sections[0].body and "20" in r.document.sections[0].body


def test_regenerate_selected_section_with_feedback():
    svc = make_service()
    r = svc.start(COURSE, req("participant_guide"))
    n_before = len(svc.writer.calls)
    r = svc.review(r.thread_id, r.document, approve=False, feedback="Make it friendlier", sections=[3])
    assert r.status == "in_review" and len(svc.writer.calls) == n_before + 1
    assert svc.writer.calls[-1].feedback == "Make it friendlier" and svc.writer.calls[-1].heading.startswith("Module 2")


def test_regenerate_needs_feedback_or_sections():
    svc = make_service()
    r = svc.start(COURSE, req("course_description"))
    with pytest.raises(ValueError):
        svc.review(r.thread_id, r.document, approve=False)


def test_all_sections_failing_reports_the_real_reason():
    def boom(w):
        raise RuntimeError("invalid api key")

    r = make_service(RecordingWriter(boom)).start(COURSE, req("course_description"))
    assert r.status == "failed" and "invalid api key" in r.errors[0]


def test_unknown_type_and_template_are_rejected():
    svc = make_service()
    with pytest.raises(ValueError, match="Unknown document type"):
        svc.start(COURSE, req("nope"))
    with pytest.raises(ValueError, match="Unknown template"):
        svc.start(COURSE, req("course_description", template_id="other"))


def test_state_survives_restart_with_sqlite(tmp_path):
    from langgraph.checkpoint.sqlite import SqliteSaver
    db = tmp_path / "a4.sqlite"
    tid = make_service(saver=SqliteSaver(sqlite3.connect(db, check_same_thread=False))).start(COURSE, req("course_description")).thread_id
    svc2 = make_service(saver=SqliteSaver(sqlite3.connect(db, check_same_thread=False)))
    r = svc2.get(tid)
    assert r.status == "in_review"
    assert svc2.review(tid, r.document, approve=True).status == "approved"


def test_email_only_for_approved_documents(tmp_path):
    sent = []
    pdf = tmp_path / "d.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    svc = make_service(send=lambda *a: sent.append(a))
    r = svc.start(COURSE, req("course_description"))
    with pytest.raises(ValueError, match="approved"):
        svc.email_approved(r.thread_id, "a@b.com")
    svc.graph.update_state(svc._cfg(r.thread_id), {"pdf_path": str(pdf), "status": "approved"}, as_node="export")
    assert svc.get(r.thread_id).status == "approved"
    assert svc.email_approved(r.thread_id, "a@b.com; c@d.org") == ["a@b.com", "c@d.org"]
    assert sent[0][0] == ["a@b.com", "c@d.org"] and sent[0][3] == str(pdf)
