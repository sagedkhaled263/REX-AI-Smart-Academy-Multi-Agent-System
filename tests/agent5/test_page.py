"""Drives the real Streamlit app (app/main.py) with a fake model and a fake course list: no keys, no network."""
from pathlib import Path
import subprocess
import pytest
import streamlit as st
from langgraph.checkpoint.memory import InMemorySaver
from streamlit.testing.v1 import AppTest
from src.agent5 import config
from src.agent5.channels import options as channel_options
from src.agent5.service import MarketingService
from tests.agent5.helpers import COURSE
from tests.agent5.test_service import Model, lookup
from tests.helpers import signed_in_admin_app

MAIN = str(Path(__file__).resolve().parents[2] / "app" / "main.py")
COURSES = [(COURSE.course_id, "Medical Coding Basics | Beginner | 2026-10-30")]
NAMES = dict(channel_options("en"))
@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """PDFs go to a temporary folder (never the project's output/), and the PDF cache starts empty."""
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "out")
    st.cache_data.clear()

def build_app(monkeypatch, *, service=None, courses=COURSES):
    st.cache_resource.clear()
    model = Model()
    service = service or MarketingService(model, InMemorySaver(), course_lookup=lookup,
                                          now=lambda: "2026-11-02T10:00:00+00:00")
    monkeypatch.setattr("app.agent5_page.build_default_service", lambda: service)
    monkeypatch.setattr("app.agent5_page.course_options", lambda: courses)
    at = signed_in_admin_app(MAIN).run()
    next(b for b in at.button if b.label == "Admin").click().run()
    at.sidebar.radio[0].set_value("AI Marketing").run()
    at.service, at.model = service, model
    return at


@pytest.fixture
def app(monkeypatch):
    return build_app(monkeypatch)


@pytest.fixture
def form_app(app):
    click(app, "Form")
    return app


def click(at, label):
    next(b for b in at.button if b.label == label).click().run()


def fill_and_generate(at, audience="Newly hired nurses", platforms=("whatsapp",), **extra):
    at.text_input(key="a5_audience").set_value(audience)
    at.multiselect(key="a5_platforms").set_value(list(platforms))
    for key, value in extra.items():
        at.text_input(key=f"a5_{key}").set_value(value)
    click(at, "Generate campaign")


def part_box(at, channel, variation, label):
    return next(t for t in at.text_area if t.key and t.key.endswith(f"_{channel}_{variation}_{label}"))


def thread_id(at):
    return at.session_state["a5_tid"]


def test_opening_the_page_offers_two_ways_to_work(app):
    assert not app.exception
    assert any("AI Marketing" in s.value for s in app.subheader)
    labels = [b.label for b in app.button]
    assert "Form" in labels and "Chat" in labels and not app.text_input


def test_form_creates_a_campaign_waiting_for_approval(form_app):
    fill_and_generate(form_app, budget="5000 USD", cta="Register today")
    assert not form_app.exception, form_app.exception
    snap = form_app.service.snapshot(thread_id(form_app))
    assert snap.status == "awaiting_approval" and snap.campaign.brief.budget == 5000
    assert snap.campaign.brief.currency == "USD" and snap.campaign.brief.cta == "Register today"
    # the fake model's WhatsApp text does not contain the CTA word for word, so the gate must refuse it
    assert not snap.can_approve and any("cannot be approved yet" in e.value for e in form_app.error)
    assert any("call to action" in m.value and m.value.startswith("- whatsapp / variation 1") for m in form_app.markdown)
    assert any("Medical Coding Basics" in s.value for s in form_app.subheader)
    assert [b.label for b in form_app.button if b.label in ("Approve", "Save my edits", "Reject")] == ["Approve", "Save my edits", "Reject"]
    assert not form_app.service.snapshot(thread_id(form_app)).approved_at


def test_a_bad_form_shows_a_message_and_starts_nothing(form_app):
    fill_and_generate(form_app, audience="ab", platforms=())
    assert any("Please check the form" in e.value for e in form_app.error)
    assert form_app.service.recent() == [] and form_app.model.calls == []
    fill_and_generate(form_app, platforms=("whatsapp",), budget="lots")
    assert any("whole number" in e.value for e in form_app.error) and form_app.model.calls == []


def test_approving_ends_in_a_read_only_copyable_view(form_app):
    fill_and_generate(form_app)
    assert not form_app.error
    click(form_app, "Approve")
    assert not form_app.exception
    snap = form_app.service.snapshot(thread_id(form_app))
    assert snap.status == "approved"
    assert any("Approved at 2026-11-02T10:00:00+00:00" in s.value for s in form_app.success)
    assert not form_app.text_area and [b.label for b in form_app.button if b.label == "Approve"] == []
    assert any("never posts or sends" in s.value for s in form_app.success)


def test_a_bad_edit_blocks_approval_until_it_is_fixed(form_app):
    fill_and_generate(form_app)
    part_box(form_app, "whatsapp", 1, "BODY").set_value("We guarantee you a job after this course.")
    click(form_app, "Approve")
    snap = form_app.service.snapshot(thread_id(form_app))
    assert snap.status == "awaiting_approval" and not snap.can_approve
    assert any("cannot be approved yet" in e.value for e in form_app.error)
    assert any("Cannot approve yet" in w.value for w in form_app.warning)
    part_box(form_app, "whatsapp", 1, "BODY").set_value("Learn medical coding in 30 hours with hands-on practice.")
    click(form_app, "Approve")
    assert form_app.service.snapshot(thread_id(form_app)).status == "approved"


def test_save_my_edits_stores_the_text(form_app):
    fill_and_generate(form_app)
    part_box(form_app, "whatsapp", 2, "BODY").set_value("Build real chart-reading skills in 30 hours.")
    click(form_app, "Save my edits")
    snap = form_app.service.snapshot(thread_id(form_app))
    assert snap.campaign.channels[0].variations[1].parts["BODY"] == "Build real chart-reading skills in 30 hours."
    assert snap.can_approve


def test_regenerate_one_channel_calls_only_that_channel(form_app):
    fill_and_generate(form_app)
    form_app.model.calls.clear()
    click(form_app, f"Regenerate {NAMES['whatsapp']}")
    assert form_app.model.calls == ["whatsapp"] and not form_app.exception
    click(form_app, "Regenerate the strategy")
    assert form_app.model.calls == ["whatsapp", "strategy"]


def test_reject_keeps_the_reason_and_shows_it(form_app):
    fill_and_generate(form_app)
    next(t for t in form_app.text_input if t.key and t.key.startswith("a5_reason_")).set_value("Wrong audience")
    click(form_app, "Reject")
    assert form_app.service.snapshot(thread_id(form_app)).status == "rejected"
    assert any("Wrong audience" in i.value for i in form_app.info)


def test_new_campaign_returns_to_the_brief_and_the_old_one_stays_reachable(form_app):
    fill_and_generate(form_app)
    old = thread_id(form_app)
    click(form_app, "← New campaign")
    assert form_app.session_state["a5_tid"] is None and form_app.text_input
    labels = [b.label for b in form_app.button]
    assert any(label.startswith("Medical Coding Basics - waiting for your approval") for label in labels)
    next(b for b in form_app.button if b.label.startswith("Medical Coding Basics - waiting")).click().run()
    assert thread_id(form_app) == old and any(b.label == "Approve" for b in form_app.button)


def test_a_pending_campaign_can_be_reopened_in_a_brand_new_browser_session(monkeypatch, form_app):
    fill_and_generate(form_app)
    again = build_app(monkeypatch, service=form_app.service)             # same checkpoints, empty session state
    click(again, "Form")
    next(b for b in again.button if b.label.startswith("Medical Coding Basics - waiting")).click().run()
    assert any(b.label == "Approve" for b in again.button) and not again.exception


def test_chat_mode_reaches_the_same_service(app):
    click(app, "Chat")
    assert any("Which approved course" in m.markdown[0].value for m in app.chat_message)
    for answer in ["1", "Newly hired nurses", "whatsapp", "3", "skip", "skip", "skip", "1", "yes"]:
        app.chat_input[0].set_value(answer).run()
    assert not app.exception, app.exception
    snap = app.service.snapshot(thread_id(app))
    assert snap.status == "awaiting_approval" and snap.campaign.brief.cta is None
    assert snap.campaign.brief.objective.value == "registrations" and [c.value for c in snap.campaign.brief.channels] == ["whatsapp"]
    click(app, "Approve")
    assert app.service.snapshot(thread_id(app)).status == "approved"


def test_no_approved_course_explains_what_to_do(monkeypatch):
    at = build_app(monkeypatch, courses=[])
    assert any("no approved curriculum" in i.value for i in at.info) and not [b for b in at.button if b.label in ("Form", "Chat")]


def test_a_missing_api_key_is_shown_as_a_message(monkeypatch):
    st.cache_resource.clear()

    def boom():
        raise RuntimeError("GROQ_API_KEY is not set. Put it in your .env file (never in the code).")

    monkeypatch.setattr("app.agent5_page.build_default_service", boom)
    at = signed_in_admin_app(MAIN).run()
    next(b for b in at.button if b.label == "Admin").click().run()
    at.sidebar.radio[0].set_value("AI Marketing").run()
    assert any("GROQ_API_KEY is not set" in e.value for e in at.error) and not at.exception


def test_form_mode_chat_bar_hint_mentions_chat_mode(form_app):
    form_app.chat_input[0].set_value("hello").run()
    assert any("Form mode" in m.markdown[0].value for m in form_app.chat_message)
    
    


def downloads(at):
    return [d.proto.label for d in at.get("download_button")]


def test_draft_pdf_preview_includes_unsaved_edits(form_app, tmp_path):
    fill_and_generate(form_app)
    assert "Download draft PDF" not in downloads(form_app)
    part_box(form_app, "whatsapp", 1, "BODY").set_value("A reviewer rewrote this message.")
    click(form_app, "Preview draft PDF")
    assert not form_app.exception and not form_app.error
    assert "Download draft PDF" in downloads(form_app)
    folder = tmp_path / "out" / thread_id(form_app)
    (pdf,) = list(folder.glob("*_DRAFT.pdf"))
    assert pdf.read_bytes().startswith(b"%PDF")
    assert "A reviewer rewrote this message." in subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
    assert form_app.service.snapshot(thread_id(form_app)).campaign.channels[0].variations[0].parts["BODY"] == "A reviewer rewrote this message."


def test_approved_campaign_offers_the_final_pdf_once(form_app, tmp_path):
    fill_and_generate(form_app)
    assert "Download the PDF" not in downloads(form_app)
    click(form_app, "Approve")
    assert not form_app.exception and "Download the PDF" in downloads(form_app)
    (pdf,) = list((tmp_path / "out" / thread_id(form_app)).glob("*.pdf"))
    assert not pdf.name.endswith("_DRAFT.pdf") and pdf.read_bytes().startswith(b"%PDF")
    form_app.run()                                   # another rerun reuses the cached PDF instead of rendering again
    assert len(list((tmp_path / "out" / thread_id(form_app)).glob("*.pdf"))) == 1 and "Download the PDF" in downloads(form_app)


def test_a_pdf_failure_is_a_message_and_the_text_stays_usable(form_app, monkeypatch):
    fill_and_generate(form_app)
    monkeypatch.setattr("src.agent5.pdf_export.export_pdf", lambda *a, **k: (_ for _ in ()).throw(OSError("pango missing")))
    click(form_app, "Preview draft PDF")
    assert any("The PDF could not be created: pango missing" in e.value for e in form_app.error) and not form_app.exception
    click(form_app, "Approve")
    assert any("pango missing" in e.value for e in form_app.error)
    assert form_app.service.snapshot(thread_id(form_app)).status == "approved" and form_app.code