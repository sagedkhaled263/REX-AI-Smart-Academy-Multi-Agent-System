"""The Orchestrator screen: the logic of `send`, and the real Streamlit app driven with AppTest."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from app import orchestrator_page as page
from tests.orchestrator.helpers import World, approved_record

MAIN = Path(__file__).resolve().parents[2] / "app" / "main.py"


def test_send_adds_both_sides_to_the_transcript_and_keeps_the_session(tmp_path):
    w, store = World(tmp_path), {}
    page.send("how much is the Flutter course?", w.service, store)
    page.send("find tenders in Egypt", w.service, store)
    log = page.history(store)
    assert [t["role"] for t in log] == ["assistant", "user", "assistant", "user", "assistant"]
    assert "IT Training Services" in log[-1]["text"] and store[page.SESSION_KEY]
    assert w.chat.calls[0][0].startswith("orch-")                      # one session, one Agent 1 conversation


def test_send_survives_a_failing_service():
    class Broken:
        def handle(self, *a): raise RuntimeError("down")
    store = {}
    page.send("hello", Broken(), store)
    assert "something went wrong" in page.history(store)[-1]["text"].lower() and "down" in page.history(store)[-1]["text"]


def test_send_lists_what_is_waiting_and_the_files_to_download(tmp_path):
    w, store = World(tmp_path, records=[approved_record("c1")]), {}
    page.send("create a curriculum for Medical Coding Fundamentals", w.service, store)
    for answer in ["nurses", "1", "an outcome", "done", "12", "skip", "skip", "skip", "skip", "yes"]:
        page.send(answer, w.service, store)
    assert store[page.WAITING_KEY] == ["curriculum: Medical Coding Fundamentals"]
    page.send("approve", w.service, store)
    assert store[page.WAITING_KEY] == [] and page.history(store)[-1]["files"][0][0] == "Approved curriculum (PDF)"


def _app(w):
    page._service = lambda: w.service                                  # the real page, a fake world behind it
    at = AppTest.from_file(str(MAIN), default_timeout=30)
    at.session_state["view"], at.session_state["agent"] = "admin", "Orchestrator"
    return at.run()


def test_the_admin_portal_opens_on_the_orchestrator_and_answers(tmp_path):
    at = _app(World(tmp_path))
    assert not at.exception and "Orchestrator" in at.sidebar.radio[0].options
    assert any("REX orchestrator" in m.value for m in at.chat_message[0].markdown)        # the greeting
    at.chat_input[0].set_value("find tenders in Egypt").run()
    assert not at.exception
    texts = [m.value for cm in at.chat_message for m in cm.markdown]
    assert any("IT Training Services" in t for t in texts)


def test_a_full_conversation_in_the_real_app_shows_the_waiting_draft(tmp_path):
    at = _app(World(tmp_path, records=[approved_record("c1")]))
    for text in ["create a curriculum for Medical Coding Fundamentals", "nurses", "1", "an outcome", "done", "12",
                 "skip", "skip", "skip", "skip", "yes"]:
        at = at.chat_input[0].set_value(text).run()
        assert not at.exception, text
    assert any("Waiting for your decision" in i.value and "Medical Coding Fundamentals" in i.value for i in at.info)
    assert any("Draft curriculum ready" in m.value for cm in at.chat_message for m in cm.markdown)
