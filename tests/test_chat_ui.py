import pytest
from streamlit.testing.v1 import AppTest

from app import chat_ui
from src.intake import engine as e

AGENT = "Curriculum Research"


def factory():
    return e.Intake("T", [e.Question("name", "Name", "What is the name?", e.text(3)),
                          e.Question("hours", "Hours", "How many hours?", e.integer(1, 9))],
                    lambda a: dict(a), intro="Hello")


def test_chat_lifecycle_without_streamlit():
    store: dict = {}
    assert chat_ui.mode(AGENT, store) is None and not chat_ui.is_active(AGENT, store)
    chat_ui.set_mode(AGENT, chat_ui.CHAT, factory, store)
    assert chat_ui.is_active(AGENT, store)
    assert [r for r, _ in chat_ui.session(AGENT, store).transcript] == ["assistant", "assistant"]
    chat_ui.handle_message(AGENT, "Widget", store)
    assert chat_ui.progress(AGENT, store) == (1, 2) and not chat_ui.ready(AGENT, store)
    chat_ui.handle_message(AGENT, "4", store)
    chat_ui.handle_message(AGENT, "yes", store)
    assert chat_ui.ready(AGENT, store)
    assert chat_ui.take_result(AGENT, store) == {"name": "Widget", "hours": 4}
    assert not chat_ui.ready(AGENT, store) and chat_ui.progress(AGENT, store) == (0, 2)   # fresh conversation
    with pytest.raises(ValueError):
        chat_ui.take_result(AGENT, store)


def test_switching_to_form_or_none_drops_the_conversation():
    store: dict = {}
    chat_ui.set_mode(AGENT, chat_ui.CHAT, factory, store)
    chat_ui.set_mode(AGENT, chat_ui.FORM, store=store)
    assert chat_ui.mode(AGENT, store) == "form" and chat_ui.session(AGENT, store) is None
    chat_ui.handle_message(AGENT, "ignored", store)          # no session: silently ignored
    with pytest.raises(ValueError):
        chat_ui.set_mode(AGENT, chat_ui.CHAT, None, store)


def test_supports_exactly_the_dual_mode_agents():
    for agent in ("Curriculum Research", "Educational Content", "AI Marketing"):
        assert chat_ui.supports(agent)
    assert not chat_ui.supports("Tender Research") and not chat_ui.supports("REX Assistant")


def gate_app():
    import streamlit as st
    from app import chat_ui as ui
    from src.intake import engine as eng

    def factory():
        return eng.Intake("T", [eng.Question("name", "Name", "What is the name?", eng.text(3))], lambda a: a)

    chosen = ui.mode_gate("Curriculum Research", factory)
    st.write(f"chosen={chosen}")
    if chosen == "chat":
        ui.render_chat("Curriculum Research")


def test_mode_gate_shows_two_buttons_then_the_chat():
    at = AppTest.from_function(gate_app).run()
    assert [b.label for b in at.button] == ["Form", "Chat"] and at.markdown[-1].value == "chosen=None"
    at.button[1].click().run()
    assert any(m.value == "chosen=chat" for m in at.markdown)
    assert any("What is the name?" in m.value for m in at.markdown)
    assert any(b.label == "Change mode" for b in at.button) and len(at.chat_message) == 1
    next(b for b in at.button if b.label == "Change mode").click().run()
    assert [b.label for b in at.button] == ["Form", "Chat"]


def test_long_user_messages_are_shortened_in_the_transcript():
    text = chat_ui._short("x" * 5000)
    assert len(text) < 300 and "5,000 characters" in text
    assert chat_ui._short("short") == "short"