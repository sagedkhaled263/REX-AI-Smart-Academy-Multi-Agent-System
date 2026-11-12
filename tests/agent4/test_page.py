"""Drives the real Streamlit app (app/main.py) with a fake LLM: no keys, no network."""
import dataclasses
from pathlib import Path

import pytest
import streamlit as st
from langgraph.checkpoint.memory import InMemorySaver
from streamlit.testing.v1 import AppTest
from tests.helpers import signed_in_admin_app

from src.agent3.schemas import Agent3Response, Assessment, Curriculum, Module
from src.agent4 import render as a4_render, service as a4_service
from src.agent4.builder import build_document
from src.agent4.doc_types import get_spec
from src.agent4.graph import build_graph
from src.agent4.history import Agent3Record
from tests.agent4.helpers import RecordingWriter

MAIN = str(Path(__file__).resolve().parents[2] / "app" / "main.py")


def agent3_response(status="in_review") -> Agent3Response:
    cur = Curriculum(
        title="Intro to Testing", objectives=["Learn testing"], target_audience="Junior QA", prerequisites=["None"],
        learning_outcomes=["Write test cases"],
        modules=[Module(title="Basics", hours=4, topics=["Principles"], practical_exercise="Lab", covers_outcomes=[0], source_ids=["S1"]),
                 Module(title="Design", hours=6, topics=["Techniques"], practical_exercise="Lab 2", covers_outcomes=[0], source_ids=["S1"])],
        assessments=[Assessment(name="Quiz", type="quiz", description="d")], capstone_project="Test an app")
    return Agent3Response(thread_id="t3", status=status, curriculum=cur)


def build_app(monkeypatch, tmp_path):
    st.cache_resource.clear()
    monkeypatch.setattr("app.agent4_page.list_agent3_history", lambda: [])   # never read the real Agent 3 database
    writer = RecordingWriter()
    graph = build_graph(
        generate=lambda course, r, existing, only, fb: build_document(get_spec(r.doc_type), course, r, writer,
                                                                      existing=existing, only=only, feedback=fb),
        export=lambda doc, approved: a4_render.export_pdf(doc, approved=approved, out_dir=tmp_path),
        checkpointer=InMemorySaver())
    monkeypatch.setattr("app.agent4_page.build_default_service", lambda: a4_service.Agent4Service(graph))
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    at = signed_in_admin_app(MAIN)
    at.session_state["resp"] = agent3_response()
    at.run()
    next(b for b in at.button if b.label == "Admin").click().run()
    at.sidebar.radio[0].set_value("Educational Content").run()
    at.writer = writer
    return at
@pytest.fixture
def app(monkeypatch, tmp_path):
    """The page in Form mode (what these tests always exercised)."""
    at = build_app(monkeypatch, tmp_path)
    next(b for b in at.button if b.label == "Form").click().run()
    return at


@pytest.fixture
def chat_app(monkeypatch, tmp_path):
    at = build_app(monkeypatch, tmp_path)
    next(b for b in at.button if b.label == "Chat").click().run()
    return at

def click(at, label):
    next(b for b in at.button if b.label == label).click().run()


def test_page_loads_inside_main_without_errors(app):
    assert not app.exception
    assert any("Educational Content" in s.value for s in app.subheader)
    assert len(app.selectbox(key="a4_type").options) == 10


def test_agent3_curriculum_flows_into_agent4_and_back_out_as_approved_pdf(app):
    app.text_input(key="a4_audience").set_value("Prospective participants").run()
    click(app, "Generate document")
    assert not app.exception, app.exception
    # review screen: generated sections are editable text areas, data sections are not
    boxes = [t for t in app.text_area if t.key and t.key.startswith("a4_txt_")]
    assert len(boxes) == 3                                           # overview, who, assessment
    assert any("Intro to Testing" in m.value for m in app.markdown)  # course facts came from Agent 3
    boxes[0].set_value(boxes[0].value + " Reviewer added this sentence.").run()
    click(app, "Approve and create the PDF")
    assert not app.exception, app.exception
    assert any("Approved" in s.value for s in app.success)
    resp = app.session_state["a4_resp"]
    assert resp.status == "approved" and Path(resp.pdf_path).exists()
    assert any(s.origin == "edited" for s in resp.document.sections)


def test_invalid_edit_blocks_approval_and_shows_why(app):
    app.text_input(key="a4_audience").set_value("Prospective participants").run()
    click(app, "Generate document")
    box = next(t for t in app.text_area if t.key and t.key.startswith("a4_txt_"))
    box.set_value("This course is officially accredited by ISTQB.").run()
    click(app, "Approve and create the PDF")
    assert app.session_state["a4_resp"].status == "in_review"
    assert any("cannot be approved" in e.value for e in app.error)


def test_regenerate_without_feedback_or_selection_warns(app):
    app.text_input(key="a4_audience").set_value("Prospective participants").run()
    click(app, "Generate document")
    click(app, "Regenerate")
    assert any("feedback" in w.value.lower() for w in app.warning)


def test_agents_with_a_page_do_not_show_the_placeholder(app):
    # AI Marketing used to be a "will be connected" stub; it has a real page now.
    app.sidebar.radio[0].set_value("AI Marketing").run()
    assert not app.exception
    assert not any("will be connected" in i.value for i in app.info)


def test_generate_is_disabled_without_a_course(monkeypatch):
    st.cache_resource.clear()
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr("app.agent4_page.list_agent3_history", lambda: [])
    at = signed_in_admin_app(MAIN).run()
    next(b for b in at.button if b.label == "Admin").click().run()
    at.sidebar.radio[0].set_value("Educational Content").run()
    next(b for b in at.button if b.label == "Form").click().run()      # NEW
    assert not at.exception
    assert next(b for b in at.button if b.label == "Generate document").disabled
    assert any("No curriculum found" in i.value for i in at.info)


def test_an_earlier_agent3_curriculum_can_be_picked(app, monkeypatch):
    cur = agent3_response().curriculum
    old = Agent3Record("old1", "Earlier Course", "approved", "2026-10-01T10:00:00",
                       cur.model_copy(update={"title": "Earlier Course"}), "Advanced", "Healthcare", "Egypt", "JCI")
    new = dataclasses.replace(old, thread_id="new1", title="Newest Course", status="in_review", saved_at="2026-10-22T09:00:00")
    monkeypatch.setattr("app.agent4_page.list_agent3_history", lambda: [new, old])
    app.run()
    pick = app.selectbox(key="a4_a3_pick")
    assert len(pick.options) == 2 and pick.options[0].startswith("Newest Course")
    pick.select("old1").run()
    assert any("not approved" in w.value for w in app.warning) is False      # the older one is approved
    app.text_input(key="a4_audience").set_value("Prospective participants").run()
    click(app, "Generate document")
    assert not app.exception, app.exception
    doc = app.session_state["a4_resp"].document
    assert doc.course_title == "Earlier Course"
    assert "Healthcare" in doc.sections[0].body and "JCI" in doc.sections[0].body
    
    
# ---------------------------------------------------------------- chat mode
def say(at, text):
    at.chat_input[0].set_value(text).run()


def test_opening_the_page_offers_form_and_chat(monkeypatch, tmp_path):
    at = build_app(monkeypatch, tmp_path)
    labels = [b.label for b in at.button]
    assert "Form" in labels and "Chat" in labels and not at.selectbox


def test_chat_with_an_agent3_curriculum_produces_the_same_review_screen(chat_app):
    assert any("Which document type" in m.value for m in chat_app.markdown)
    for answer in ["1", "1", "1", "Prospective participants", "1", "skip", "yes"]:
        say(chat_app, answer)
    assert not chat_app.exception, chat_app.exception
    resp = chat_app.session_state["a4_resp"]
    assert resp.status == "in_review" and resp.document.course_title == "Intro to Testing"
    boxes = [t for t in chat_app.text_area if t.key and t.key.startswith("a4_txt_")]
    assert len(boxes) == 3
    click(chat_app, "Approve and create the PDF")
    assert chat_app.session_state["a4_resp"].status == "approved"


def test_chat_accepts_a_pasted_course_json(chat_app):
    from tests.agent4.helpers import COURSE
    for answer in ["1", "2", COURSE.model_dump_json(), "Readers", "2", "skip", "yes"]:
        say(chat_app, answer)
    assert not chat_app.exception, chat_app.exception
    doc = chat_app.session_state["a4_resp"].document
    assert doc.course_title == COURSE.title and doc.language == "ar"


def test_json_question_offers_an_example_download(chat_app):
    for answer in ["1", "2"]:
        say(chat_app, answer)
    assert any("Download an example" in str(d.proto.label) for d in chat_app.get("download_button"))


def test_new_document_in_chat_mode_starts_over(chat_app):
    for answer in ["1", "1", "1", "Prospective participants", "1", "skip", "yes"]:
        say(chat_app, answer)
    click(chat_app, "← New document")
    assert chat_app.session_state["a4_resp"] is None
    assert any("Which document type" in m.value for m in chat_app.markdown)
    assert not any(b.label == "Approve and create the PDF" for b in chat_app.button)


def test_bad_pasted_json_keeps_the_question_open(chat_app):
    for answer in ["1", "2", "{oops"]:
        say(chat_app, answer)
    assert any("not a valid course" in m.value for m in chat_app.markdown)
    assert chat_app.session_state.get("a4_resp") is None