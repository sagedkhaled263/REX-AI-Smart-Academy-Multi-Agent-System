"""The chat version of Agent 2's questions, and the Tender Research page driven in Form and Chat mode."""
from datetime import date
from pathlib import Path

import streamlit as st

from src.agent2.intake import build_intake
from src.agent2.schemas import RunReport, SearchPrefs
from src.agent2.store import TenderStore
from tests.helpers import signed_in_admin_app

MAIN = str(Path(__file__).resolve().parents[2] / "app" / "main.py")


def run(messages):
    it = build_intake()
    state, _ = it.start()
    replies = [it.reply(state, m) for m in messages]
    return it, state, replies


def test_every_answer_builds_the_same_prefs_as_the_form():
    it, state, _ = run(["1", "1, 3", "a ministry", "locally registered company", "2026-12-01", "2027-03-31"])
    assert it.reply(state, "yes") == ["Great. Starting now."]
    assert state.result == SearchPrefs(
        countries=["Egypt"], categories=["Education and Training", "Professional Development"], focus="a ministry",
        eligibility="locally registered company", deadline_from=date(2026, 12, 1), deadline_until=date(2027, 3, 31))


def test_skipping_everything_means_search_everything():
    it, state, _ = run(["skip"] * 6)
    it.reply(state, "yes")
    assert state.result == SearchPrefs() and state.result.is_default()


def test_names_all_and_doesnt_matter_are_understood():
    it, state, _ = run(["egypt, saudi arabia", "doesn't matter", "skip", "skip", "skip", "skip"])
    it.reply(state, "yes")
    assert state.result.countries == ["Egypt", "Saudi Arabia"] and state.result.categories == []


def test_wrong_answers_are_explained_and_asked_again():
    it, state, replies = run(["9"])
    assert "did not understand" in replies[0][0]
    _, _, replies = run(["skip", "skip", "skip", "skip", "tomorrow"])
    assert "YYYY-MM-DD" in replies[-1][0]
    _, _, replies = run(["skip", "skip", "skip", "skip", "doesn't matter"])
    assert "skip" in replies[-1][0]


def test_a_deadline_range_that_ends_before_it_starts_cannot_be_submitted():
    it, state, _ = run(["skip", "skip", "skip", "skip", "2027-01-01", "2026-01-01"])
    assert "starts after it ends" in it.reply(state, "yes")[0] and state.phase != "done"


# ------------------------------------------------------------------ the page
def build_app(monkeypatch, tmp_path, captured):
    st.cache_resource.clear()
    store = TenderStore(tmp_path / "t.sqlite")
    monkeypatch.setattr("app.agent2_page.get_store", lambda: store)
    monkeypatch.setattr("app.agent2_page.pipeline.build_default", lambda: (None, None, None))

    def fake_run(search_fn, extract_fn, store, rescan=False, prefs=None, progress=None, **kw):
        captured.append((prefs, rescan))
        return RunReport(scope=prefs.describe())
    monkeypatch.setattr("app.agent2_page.pipeline.run", fake_run)
    at = signed_in_admin_app(MAIN)
    at.run()
    next(b for b in at.button if b.label == "Admin").click().run()
    at.sidebar.radio[0].set_value("Tender Research").run()
    return at


def test_the_page_offers_form_and_chat_and_both_run_the_same_search(monkeypatch, tmp_path):
    captured = []
    at = build_app(monkeypatch, tmp_path, captured)
    assert {b.label for b in at.button} >= {"Form", "Chat"}

    next(b for b in at.button if b.label == "Chat").click().run()                 # chat mode
    for message in ["2", "skip", "banking", "skip", "skip", "skip", "yes"]:
        at.chat_input[0].set_value(message).run()
    assert not at.exception
    prefs, _ = captured[-1]
    assert prefs == SearchPrefs(countries=["Saudi Arabia"], focus="banking")
    assert any("Searched for" in c.value for c in at.caption)                     # the report is shown

    next(b for b in at.button if b.label == "Change mode").click().run()           # form mode
    next(b for b in at.button if b.label == "Form").click().run()
    at.text_input[0].set_value("banking")                                          # a form commits on submit
    next(b for b in at.button if b.label == "Search for new tenders now").click().run()
    assert captured[-1][0] == SearchPrefs(focus="banking"), (captured[-1][0], [t.label for t in at.text_input])
