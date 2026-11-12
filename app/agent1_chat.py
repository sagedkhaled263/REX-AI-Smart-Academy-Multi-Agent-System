"""REX Assistant (Agent 1) for the Streamlit chat bars: understand -> search the vector store -> reply."""
import streamlit as st

from app import chat_ui

from src.agent1.offline_indexing.embed import sentence_transformer_embedder
from src.agent1.online_pipeline.chat import GREETING, respond
from src.agent1.online_pipeline.intake import build_intake
from src.agent1.online_pipeline.llm import groq_llm
from src.agent1.online_pipeline.profile import DELIVERY_CHOICES, QUESTIONS, LeadProfile
from src.agent1.online_pipeline.retrieval import known_values


@st.cache_resource(show_spinner="Loading REX Assistant...")
def _engine():
    embed, llm = sentence_transformer_embedder(), groq_llm()
    options = {"departments": known_values("department"), "levels": known_values("skill_level")}
    return embed, llm, options


def greeting() -> str:
    return GREETING


@st.cache_data
def _levels() -> list[str]:
    """Skill levels that really exist in the course data (cheap: does not load the embedding model)."""
    try:
        return known_values("skill_level")
    except Exception:
        return ["Beginner", "Intermediate"]


ANY = "Doesn't matter"


def _finish(key: str, profile: LeadProfile) -> None:
    """Both modes end here: store the answers, and let the chat open with a first suggestion if any were given."""
    slot = f"profile_{key}"
    st.session_state[slot] = profile
    st.session_state[f"{slot}_last"] = profile
    st.session_state[f"auto_{key}"] = not profile.is_empty()   # answers given: suggest courses without typing
    st.rerun()


def _intake_form(key: str, levels: list[str]) -> None:
    last = st.session_state.get(f"profile_{key}_last") or LeadProfile()
    with st.form(f"intake_{key}"):
        st.markdown("**Before we start** - a few quick questions so I can suggest the right course. "
                    "Skip any you like; I'll treat it as *doesn't matter*.")
        background = st.text_input(QUESTIONS["background"], value=last.background, placeholder="e.g. nurse, CS student")
        career = st.text_input(QUESTIONS["career_path"], value=last.career_path, placeholder="e.g. data analyst")
        c1, c2 = st.columns(2)
        level_options, delivery_options = [ANY, *levels], [ANY, *DELIVERY_CHOICES]
        level = c1.selectbox(QUESTIONS["skill_level"], level_options,
                             index=level_options.index(last.skill_level) if last.skill_level in levels else 0)
        delivery = c2.selectbox(QUESTIONS["delivery"], delivery_options,
                                index=delivery_options.index(last.delivery) if last.delivery in DELIVERY_CHOICES else 0)
        budget = c1.number_input(QUESTIONS["budget"] + " 0 = doesn't matter", min_value=0, step=500,
                                 value=int(last.max_price_egp or 0))
        hours = c2.number_input(QUESTIONS["time"] + " 0 = doesn't matter", min_value=0, step=5,
                                value=int(last.max_hours or 0))
        start = c1.form_submit_button("Start chatting", type="primary")
        skip = c2.form_submit_button("Skip the questions")
    if start or skip:
        _finish(key, LeadProfile() if skip else LeadProfile.from_answers(levels, background, career, level, delivery,
                                                                         budget, hours))


def _intake_chat(key: str, agent: str) -> None:
    """The same questions asked one by one. The text box is this page's chat bar."""
    if chat_ui.ready(agent):
        _finish(key, chat_ui.take_result(agent))
    chat_ui.render_chat(agent)
    if st.button("Skip the questions", key=f"skip_chat_{key}"):
        _finish(key, LeadProfile())
    if prompt := st.chat_input("Type your answer here", key=f"intake_in_{key}"):
        chat_ui.handle_message(agent, prompt)
        st.rerun()


def profile_for(key: str) -> LeadProfile | None:
    """The intake questions (brief, section 10), as a Form or as a Chat. Returns the answers once given or skipped,
    else shows the questions and returns None, so the chat only opens after the lead has had the chance to answer.
    Every answer is optional."""
    slot = f"profile_{key}"
    if st.session_state.get(slot) is not None:
        return st.session_state[slot]
    levels = _levels()
    agent = f"REX Assistant intake::{key}"          # its own chat_ui conversation, separate for the lead and the admin
    mode = chat_ui.mode_gate(agent, lambda: build_intake(levels))
    if mode == chat_ui.FORM:
        _intake_form(key, levels)
    elif mode == chat_ui.CHAT:
        _intake_chat(key, agent)
    return None


def edit_button(key: str) -> None:
    """Lets the lead change the answers; the chat so far stays."""
    profile = st.session_state.get(f"profile_{key}")
    label = "Change my answers" if profile is not None and not profile.is_empty() else "Answer the intake questions"
    if st.button(label, key=f"edit_profile_{key}"):
        st.session_state[f"profile_{key}"] = None
        st.rerun()


def reply(history: list[dict], message: str, profile: LeadProfile | None = None) -> str:
    """`history` is the model-format list kept per chat; it is updated in place. Never raises."""
    try:
        embed, llm, options = _engine()
        return respond(history, message, embed, llm, options, profile=profile)[0]
    except Exception as error:
        if history and history[-1]["role"] == "user":
            history.pop()   # forget the failed message so the lead can resend it
        return f"Sorry, something went wrong. Please try again.\n\n`{type(error).__name__}: {str(error)[:300]}`"
