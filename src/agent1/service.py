"""Public interface of Agent 1: what the UI and the orchestrator call (same shape as Agent 4's service).

    service = build_default_service()          # loads the embedding model once: create it once, reuse it
    r = service.chat("lead-42", "I want a beginner AI course")
    r = service.chat("lead-42", "and how much is it?")      # same thread_id: the assistant remembers the chat
"""
from __future__ import annotations

import sqlite3
import uuid
from functools import lru_cache

from .config import CHECKPOINT_DB
from .online_pipeline.answer import answer
from .online_pipeline.graph import Deps, build_graph
from .online_pipeline.profile import LeadProfile
from .online_pipeline.retrieval import catalogue, format_catalogue, hidden_by_limits, known_values, retrieve
from .online_pipeline.understand import understand
from .offline_indexing.store import STORE_DIR
from .schemas import Agent1Response


class Agent1Service:
    def __init__(self, graph):
        self.graph = graph

    @staticmethod
    def _cfg(thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}}

    def chat(self, thread_id: str | None, message: str, profile: LeadProfile | None = None) -> Agent1Response:
        """One turn. The conversation is stored per thread_id; the intake `profile` is kept once given."""
        if not (message or "").strip():
            raise ValueError("The message is empty.")
        thread_id = thread_id or uuid.uuid4().hex
        inputs: dict = {"message": message.strip()}
        if profile is not None:
            inputs["profile"] = profile.__dict__.copy()
        state = self.graph.invoke(inputs, self._cfg(thread_id))
        r = state["retrieval"]
        return Agent1Response(thread_id=thread_id, reply=state["reply"], search_query=state["plan"]["search_query"],
                              filters=r.get("applied", {}), courses=r.get("courses", []),
                              chunk_ids=[h["chunk_id"] for h in r.get("hits", [])], turns=len(state["history"]))

    def history(self, thread_id: str) -> list[dict]:
        snap = self.graph.get_state(self._cfg(thread_id))
        return list(snap.values.get("history", [])) if snap.values else []


def build_service(embed, llm, checkpointer=None, store_dir=STORE_DIR) -> Agent1Service:
    options = {"departments": known_values("department", store_dir), "levels": known_values("skill_level", store_dir)}
    deps = Deps(embed=embed, llm=llm, options=options, store_dir=store_dir, understand=understand, catalogue=catalogue,
                format_catalogue=format_catalogue, retrieve=retrieve, hidden_by_limits=hidden_by_limits, answer=answer)
    return Agent1Service(build_graph(deps, checkpointer))


@lru_cache(maxsize=1)
def build_default_service() -> Agent1Service:
    """Wires the real dependencies. Needs GROQ_API_KEY and a built vector store (offline_indexing.store)."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    from .offline_indexing.embed import sentence_transformer_embedder
    from .online_pipeline.llm import groq_llm

    CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    saver = SqliteSaver(sqlite3.connect(CHECKPOINT_DB, check_same_thread=False))
    return build_service(sentence_transformer_embedder(), groq_llm(), saver)


def run(message: str, thread_id: str | None = None, profile: LeadProfile | None = None) -> Agent1Response:
    """Orchestrator contract: one lead message in, the reply out."""
    return build_default_service().chat(thread_id, message, profile)
