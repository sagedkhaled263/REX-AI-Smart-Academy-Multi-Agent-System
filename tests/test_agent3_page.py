"""Drives app/main.py with a fake Agent 3 service: no keys, no network. Both intake modes must reach
the service with the same CurriculumRequest."""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest
from tests.helpers import signed_in_admin_app

from src.agent3.schemas import Agent3Response, AlignmentReport, CurriculumRequest, SkillLevel
from tests.agent3.helpers import make_cur

MAIN = str(Path(__file__).resolve().parents[1] / "app" / "main.py")

EXPECTED = CurriculumRequest(
    course_title="Medical Coding", target_audience="New nurses", skill_level=SkillLevel.INTERMEDIATE,
    learning_outcomes=["Assign codes", "Read a chart"], total_hours=30, industry="Healthcare",
    country="Egypt", framework="AHIMA", required_assessments="A capstone project")

NO_ALIGNMENT = AlignmentReport(framework="none", items=[], summary_note="No framework requested.")


class FakeService:
    def __init__(self):
        self.started: list[CurriculumRequest] = []

    def start(self, req):
        self.started.append(req)
        return Agent3Response(thread_id="t1", status="in_review", curriculum=make_cur(), alignment=NO_ALIGNMENT)

    def review(self, thread_id, approve, feedback=None):
        return Agent3Response(thread_id=thread_id, status="approved", curriculum=make_cur(), alignment=NO_ALIGNMENT)


@pytest.fixture
def app(monkeypatch):
    st.cache_resource.clear()
    service = FakeService()
    monkeypatch.setattr("app.agent3_page.build_default_service", lambda: service)
    at = signed_in_admin_app(MAIN).run()
    next(b for b in at.button if b.label == "Admin").click().run()
    at.sidebar.radio[0].set_value("Curriculum Research").run()
    at.service = service
    return at


def click(at, label):
    next(b for b in at.button if b.label == label).click().run()


def say(at, text):
    at.chat_input[0].set_value(text).run()


def test_opening_the_page_offers_two_ways_to_work(app):
    assert not app.exception
    labels = [b.label for b in app.button]
    assert "Form" in labels and "Chat" in labels
    assert not app.text_input                      # no form until the user chooses


def test_form_mode_still_works_as_before(app):
    click(app, "Form")
    assert len(app.text_input) >= 5 and not app.chat_message
    app.text_input[0].set_value("Medical Coding")
    app.text_input[1].set_value("New nurses")
    app.text_area[0].set_value("Assign codes\nRead a chart")
    next(b for b in app.button if b.label == "Research and generate").click().run()
    assert app.service.started and app.service.started[0].course_title == "Medical Coding"
    assert not app.exception


def test_chat_mode_asks_the_questions_and_sends_the_same_request(app):
    click(app, "Chat")
    assert any("What course would you like to create?" in m.value for m in app.markdown)
    for answer in ["Medical Coding", "New nurses", "2", "Assign codes\nRead a chart", "done", "30",
                   "Healthcare", "Egypt", "AHIMA", "A capstone project"]:
        say(app, answer)
    assert any("Here is what I understood" in m.value for m in app.markdown)
    assert not app.service.started                 # nothing is sent before the user confirms
    say(app, "yes")
    assert app.service.started == [EXPECTED]
    assert not app.exception
    assert any(b.label == "New curriculum (chat)" for b in app.button)      # result is on screen
    assert any(b.label == "Approve" for b in app.button)


def test_new_curriculum_button_starts_a_clean_conversation(app):
    click(app, "Chat")
    for answer in ["Medical Coding", "New nurses", "1", "Assign codes", "done", "10", "skip", "skip", "skip", "skip", "yes"]:
        say(app, answer)
    assert len(app.service.started) == 1
    click(app, "New curriculum (chat)")
    assert any("What course would you like to create?" in m.value for m in app.markdown)
    assert not any(b.label == "Approve" for b in app.button)
    assert len(app.service.started) == 1


def test_invalid_chat_answers_do_not_reach_the_service(app):
    click(app, "Chat")
    say(app, "ab")
    assert any("at least 3" in m.value for m in app.markdown)
    assert not app.service.started


def test_typing_in_form_mode_gets_the_hint(app):
    click(app, "Form")
    say(app, "hello")
    assert any("Form mode" in m.value for m in app.chat_message[-1].markdown)


def test_change_mode_returns_to_the_two_buttons(app):
    click(app, "Chat")
    click(app, "Change mode")
    assert "Form" in [b.label for b in app.button] and "Chat" in [b.label for b in app.button]