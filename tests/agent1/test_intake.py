"""The chat version of the REX Assistant's intake questions, and the page offering it next to the form."""
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from src.agent1.online_pipeline.intake import build_intake
from src.agent1.online_pipeline.profile import LeadProfile

MAIN = str(Path(__file__).resolve().parents[2] / "app" / "main.py")
LEVELS = ["Beginner", "Intermediate"]


def run(messages):
    it = build_intake(LEVELS)
    state, _ = it.start()
    replies = [it.reply(state, m) for m in messages]
    return it, state, replies


def test_the_chat_builds_the_same_profile_as_the_form():
    it, state, _ = run(["nurse", "data analyst", "beginner", "online", "5000", "40"])
    it.reply(state, "yes")
    assert state.result == LeadProfile.from_answers(LEVELS, "nurse", "data analyst", "Beginner", "Online", 5000, 40)
    assert state.result.constraints() == {"skill_level": "Beginner", "max_price_egp": 5000, "max_duration_hours": 40}


def test_skipping_or_doesnt_matter_gives_an_empty_profile():
    it, state, _ = run(["skip", "skip", "skip", "skip", "skip", "skip"])
    it.reply(state, "yes")
    assert state.result.is_empty()
    it, state, _ = run(["doesn't matter", "any", "doesn't matter", "doesn't matter", "doesn't matter", "doesn't matter"])
    it.reply(state, "yes")
    assert state.result.is_empty()


def test_wrong_answers_are_explained_and_asked_again():
    _, _, replies = run(["skip", "skip", "expert"])
    assert "pick one option" in replies[-1][0]
    _, _, replies = run(["skip", "skip", "skip", "skip", "lots"])
    assert "whole number" in replies[-1][0].lower() or "number" in replies[-1][0].lower()


def page(monkeypatch):
    st.cache_resource.clear()
    st.cache_data.clear()
    monkeypatch.setattr("app.agent1_chat._levels", lambda: LEVELS)
    got = []
    monkeypatch.setattr("app.agent1_chat.reply", lambda history, message, profile=None: got.append((message, profile)) or "Here are courses.")
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.run()
    next(b for b in at.button if b.label == "User").click().run()
    return at, got


def test_the_lead_can_answer_the_intake_by_chat_and_gets_a_first_suggestion(monkeypatch):
    at, got = page(monkeypatch)
    assert {b.label for b in at.button} >= {"Form", "Chat"}
    next(b for b in at.button if b.label == "Chat").click().run()
    for message in ["nurse", "skip", "1", "skip", "4000", "skip", "yes"]:
        at.chat_input[0].set_value(message).run()
    assert not at.exception
    message, profile = got[0]                                    # the chat opened with a suggestion, no typing needed
    assert "nurse" in message and profile.max_price_egp == 4000 and profile.skill_level == "Beginner"


def test_the_form_still_works(monkeypatch):
    at, got = page(monkeypatch)
    next(b for b in at.button if b.label == "Form").click().run()
    at.text_input[0].set_value("student")
    next(b for b in at.button if b.label == "Start chatting").click().run()
    assert not at.exception and got and "student" in got[0][0]


def test_the_chat_can_be_skipped_with_a_button(monkeypatch):
    at, got = page(monkeypatch)
    next(b for b in at.button if b.label == "Chat").click().run()
    next(b for b in at.button if b.label == "Skip the questions").click().run()
    assert not at.exception and got == []                        # no answers: nothing to suggest, the lead types
    assert at.chat_input and "Communicate" in at.chat_input[0].placeholder
