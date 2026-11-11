"""REX shell: landing -> User chat | Admin portal with one page per agent.
Run from the project root:  streamlit run app/main.py"""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from app import theme , chat_ui , login

st.set_page_config(page_title="REX - Andalusia Academy", layout="wide", initial_sidebar_state="expanded")

AGENTS = ["Orchestrator", "REX Assistant", "Tender Research", "Educational Content", "Curriculum Research", "AI Marketing"]

# agent name in the sidebar -> module that provides render(). Add an agent = add one line.
PAGES = {
    "Educational Content": "app.agent4_page",
    "Curriculum Research": "app.agent3_page",
    "Tender Research": "app.agent2_page",
    "AI Marketing": "app.agent5_page",
}

st.session_state.setdefault("view", "landing")      # landing | user | admin
st.session_state.setdefault("agent", AGENTS[0])


def go(view: str) -> None:
    st.session_state.view = view


def chat_bar(key: str, agent: str) -> None:
    """Bottom bar. st.chat_input is pinned to the bottom of the page by Streamlit."""
    if agent == "Orchestrator":                       # one chat that routes to all five agents
        from app import orchestrator_page
        orchestrator_page.chat_bar(key)
        return
    if chat_ui.is_active(agent):                      # NEW: Chat mode of Agent 3 / Agent 4
        if prompt := st.chat_input("Type your answer here", key=f"in_{key}"):
            chat_ui.handle_message(agent, prompt)
            st.rerun()
        return
    is_rex = agent == "REX Assistant"
    profile = None
    if is_rex:
        from app import agent1_chat
        profile = agent1_chat.profile_for(key)      # intake questions first; the chat opens after them
        if profile is None:
            return
        agent1_chat.edit_button(key)
    history = st.session_state.setdefault(f"chat_{key}", [("assistant", agent1_chat.greeting())] if is_rex else [])
    for role, text in history:
        st.chat_message(role).write(text)
    if is_rex and st.session_state.pop(f"auto_{key}", False):   # just answered the questions: no typing needed
        first = profile.intro_message()
        st.chat_message("user").write(first)
        model_history = st.session_state.setdefault(f"model_{key}", [])
        with st.spinner("REX is choosing courses for you..."):
            suggestion = agent1_chat.reply(model_history, first, profile)
        history += [("user", first), ("assistant", suggestion)]
        st.rerun()
    if prompt := st.chat_input("Communicate with agent here", key=f"in_{key}"):
        history.append(("user", prompt))
        if is_rex:
            model_history = st.session_state.setdefault(f"model_{key}", [])   # agent 1's own message format
            with st.spinner("REX is thinking..."):
                history.append(("assistant", agent1_chat.reply(model_history, prompt, profile)))
        elif chat_ui.supports(agent):                 # NEW: Form mode hint
            history.append(("assistant", "This agent is in Form mode. Choose **Chat** at the top of the page to answer by chat."))
        else:
            history.append(("assistant", f"[{agent}] not connected yet: {prompt}"))  # TODO: call orchestrator
        st.rerun()


view = st.session_state.view
if view == "landing":
    theme.apply()
    _, c1, c2, _ = st.columns([3, 1, 1, 3])
    c1.button("User", on_click=go, args=("user",), use_container_width=True)
    c2.button("Admin", on_click=go, args=("admin",), use_container_width=True)

elif view == "user":
    theme.apply("User")
    st.button("← Back", on_click=go, args=("landing",))
    chat_bar("user", "REX Assistant")

else:
    theme.apply("Admin Portal")
    login.require_login(on_back=lambda: go("landing"))      # stops here until an @andalusia.net admin signs in
    with st.sidebar:
        st.button("← Back", on_click=go, args=("landing",))
        st.radio("Agents", AGENTS, key="agent", label_visibility="collapsed")   # key= lets Streamlit own the state
    agent = st.session_state.agent
    if agent in PAGES:
        try:
            importlib.import_module(PAGES[agent]).render()
        except Exception as exc:                # one broken page must not take down the whole shell
            st.error(f"{agent} could not be loaded: {exc}")
            st.exception(exc)
    elif agent == "Orchestrator":
        from app import orchestrator_page
        orchestrator_page.render()
    elif agent == "REX Assistant":
        st.subheader("REX Assistant")           # its whole screen is the chat below
    else:
        st.info(f"{agent} will be connected here.")
    chat_bar(agent, agent)
