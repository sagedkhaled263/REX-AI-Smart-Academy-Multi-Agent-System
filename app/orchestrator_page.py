"""The Orchestrator screen of the Admin portal: one chat that reaches all five agents.

The admin types what they need in plain words; the orchestrator (src/orchestrator) picks the agent, asks the
remaining questions, and keeps every draft waiting for an explicit approval. The agents' own pages stay available
in the sidebar for editing a draft by hand.

`send` holds the logic and takes the service and the state as arguments, so it can be tested without Streamlit.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, MutableMapping

import streamlit as st

GREETING = ("Hello, I'm the REX orchestrator. Tell me what you need, in your own words:\n\n"
            "- *find training tenders in Egypt*\n- *create a curriculum for Medical Coding*\n"
            "- *create a LinkedIn campaign*  /  *write a participant guide*  (after a curriculum is approved)\n"
            "- *what's waiting for me?*\n\nDrafts always wait for your approval. Nothing is sent or published automatically.")

HISTORY_KEY, SESSION_KEY, WAITING_KEY = "orch_history", "orch_sid", "orch_waiting"


@st.cache_resource(show_spinner="Starting the orchestrator...")
def _service():
    from src.orchestrator.service import build_default_service
    return build_default_service()


def _store(store: MutableMapping | None) -> MutableMapping:
    return st.session_state if store is None else store


def history(store: MutableMapping | None = None) -> list[dict]:
    return _store(store).setdefault(HISTORY_KEY, [{"role": "assistant", "text": GREETING, "files": []}])


def send(prompt: str, service: Any = None, store: MutableMapping | None = None) -> None:
    """Handle one admin message: ask the orchestrator and add both sides to the transcript. Never raises."""
    s = _store(store)
    log = history(s)
    log.append({"role": "user", "text": prompt, "files": []})
    sid = s.setdefault(SESSION_KEY, uuid.uuid4().hex[:12])
    try:
        reply = (service or _service()).handle(sid, "admin", prompt)
    except Exception as exc:        # the chat must survive any failure
        log.append({"role": "assistant", "text": f"Sorry, something went wrong: {type(exc).__name__}: {str(exc)[:300]}", "files": []})
        return
    s[WAITING_KEY] = [f"{j.agent}: {j.title}" for j in reply.waiting]
    log.append({"role": "assistant", "text": reply.text, "files": [(a.label, a.path) for a in reply.artifacts]})


def render() -> None:
    st.subheader("Orchestrator")
    st.caption("One chat for all agents. Open an agent in the sidebar to edit its draft by hand.")
    waiting = st.session_state.get(WAITING_KEY) or []
    if waiting:
        st.info("**Waiting for your decision:** " + " | ".join(waiting))


def chat_bar(key: str) -> None:
    """The transcript and the bottom chat bar (the shell's single st.chat_input)."""
    for i, turn in enumerate(history()):
        with st.chat_message(turn["role"]):
            st.markdown(turn["text"])
            for j, (label, path) in enumerate(turn["files"]):
                file = Path(path)
                if file.exists():
                    st.download_button(f"Download: {label}", file.read_bytes(), file_name=file.name,
                                       key=f"orch_dl_{key}_{i}_{j}")
    if prompt := st.chat_input("Tell the orchestrator what you need", key=f"in_{key}"):
        with st.spinner("Working on it..."):
            send(prompt)
        st.rerun()
