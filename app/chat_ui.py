"""Shared pieces of the Form / Chat dual mode, used by the Agent 3 and Agent 4 pages and by app/main.py.

How the parts fit together
  - A page calls `mode_gate(agent, factory)`. Until the user picks Form or Chat it shows two buttons.
  - In Chat mode the page calls `render_chat(agent)` to draw the conversation. The text box is the
    shell's bottom chat bar (app/main.py), which calls `handle_message`.
  - When the conversation is finished (`ready(agent)`), the page calls `take_result(agent)`, runs the
    agent with it, and a fresh conversation is started for the next time.

All state lives in st.session_state under keys derived from the agent name. Functions take an optional
`store` (any dict) so the logic can be tested without Streamlit."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, MutableMapping

import streamlit as st

from src.intake.engine import Intake, State

CHAT_AGENTS = ("Curriculum Research", "Educational Content", "AI Marketing")     # agents that offer both modes    # agents that offer both modes
FORM, CHAT = "form", "chat"
LONG_MESSAGE = 600           # a pasted JSON would flood the transcript; longer user messages are shortened

Factory = Callable[[], Intake]


@dataclass
class ChatSession:
    factory: Factory
    intake: Intake
    state: State
    transcript: list[tuple[str, str]]       # (role, markdown)


def _s(store: MutableMapping | None) -> MutableMapping:
    return st.session_state if store is None else store


def _mode_key(agent: str) -> str:
    return f"mode::{agent}"


def _chat_key(agent: str) -> str:
    return f"chat::{agent}"


# ------------------------------------------------------------------ state (no Streamlit rendering)
def supports(agent: str) -> bool:
    return agent in CHAT_AGENTS


def mode(agent: str, store: MutableMapping | None = None) -> str | None:
    return _s(store).get(_mode_key(agent))


def session(agent: str, store: MutableMapping | None = None) -> ChatSession | None:
    return _s(store).get(_chat_key(agent))


def is_active(agent: str, store: MutableMapping | None = None) -> bool:
    return mode(agent, store) == CHAT and session(agent, store) is not None


def begin(agent: str, factory: Factory, store: MutableMapping | None = None) -> None:
    """Start (or restart) a conversation."""
    intake = factory()
    state, first = intake.start()
    _s(store)[_chat_key(agent)] = ChatSession(factory, intake, state, [("assistant", m) for m in first])


def set_mode(agent: str, value: str | None, factory: Factory | None = None,
             store: MutableMapping | None = None) -> None:
    s = _s(store)
    s[_mode_key(agent)] = value
    if value == CHAT:
        if factory is None:
            raise ValueError("Chat mode needs a flow factory.")
        begin(agent, factory, store)
    else:
        s.pop(_chat_key(agent), None)


def handle_message(agent: str, text: str, store: MutableMapping | None = None) -> None:
    sess = session(agent, store)
    if sess is None:
        return
    sess.transcript.append(("user", text))
    for reply in sess.intake.reply(sess.state, text):
        sess.transcript.append(("assistant", reply))


def ready(agent: str, store: MutableMapping | None = None) -> bool:
    sess = session(agent, store)
    return bool(sess and sess.state.phase == "done" and sess.state.result is not None)


def take_result(agent: str, store: MutableMapping | None = None) -> Any:
    """Return the finished request and start a fresh conversation, so it is never used twice."""
    sess = session(agent, store)
    if sess is None or not ready(agent, store):
        raise ValueError("The conversation is not finished.")
    result = sess.state.result
    begin(agent, sess.factory, store)
    return result


def progress(agent: str, store: MutableMapping | None = None) -> tuple[int, int]:
    sess = session(agent, store)
    return sess.intake.progress(sess.state) if sess else (0, 0)


# ------------------------------------------------------------------ rendering
def mode_gate(agent: str, factory: Factory) -> str | None:
    """Shows the two buttons until a mode is chosen; afterwards a small 'Change mode' button.
    Returns the chosen mode, or None (the page should stop rendering)."""
    current = mode(agent)
    if current is None:
        st.markdown("**How would you like to work?**")
        c1, c2 = st.columns(2)
        c1.button("Form", key=f"pick_form::{agent}", use_container_width=True,
                  on_click=set_mode, args=(agent, FORM))
        c1.caption("Fill in the fields yourself, then press the button.")
        c2.button("Chat", key=f"pick_chat::{agent}", use_container_width=True,
                  on_click=set_mode, args=(agent, CHAT, factory))
        c2.caption("Answer the same questions one by one in the chat box at the bottom.")
        return None
    st.button("Change mode", key=f"change_mode::{agent}", on_click=set_mode, args=(agent, None))
    return current


def _short(text: str) -> str:
    if len(text) <= LONG_MESSAGE:
        return text
    return text[:200].rstrip() + f" ... _(message of {len(text):,} characters)_"


def render_chat(agent: str) -> None:
    sess = session(agent)
    if sess is None:
        return
    done, total = progress(agent)
    if total:
        st.progress(min(done / total, 1.0), text=f"{done} of {total} questions answered")
    for role, text in sess.transcript:
        st.chat_message(role).markdown(_short(text) if role == "user" else text)