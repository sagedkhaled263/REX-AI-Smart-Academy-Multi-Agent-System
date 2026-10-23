"""REX Assistant (Agent 1) for the Streamlit chat bars: understand -> search the vector store -> reply."""
import streamlit as st

from src.agent1.offline_indexing.embed import sentence_transformer_embedder
from src.agent1.online_pipeline.chat import GREETING, respond
from src.agent1.online_pipeline.llm import groq_llm
from src.agent1.online_pipeline.retrieval import known_values


@st.cache_resource(show_spinner="Loading REX Assistant...")
def _engine():
    embed, llm = sentence_transformer_embedder(), groq_llm()
    options = {"departments": known_values("department"), "levels": known_values("skill_level")}
    return embed, llm, options


def greeting() -> str:
    return GREETING


def reply(history: list[dict], message: str) -> str:
    """`history` is the model-format list kept per chat; it is updated in place. Never raises."""
    try:
        embed, llm, options = _engine()
        return respond(history, message, embed, llm, options)[0]
    except Exception as error:
        if history and history[-1]["role"] == "user":
            history.pop()   # forget the failed message so the lead can resend it
        return f"Sorry, something went wrong. Please try again.\n\n`{type(error).__name__}: {str(error)[:300]}`"
