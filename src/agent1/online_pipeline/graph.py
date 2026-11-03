"""LangGraph workflow for Agent 1 (REX Assistant), the same pattern as Agents 3, 4 and 5.

    understand -+-> catalogue (the lead asked for the full list) -+-> answer -> END
                +-> search    (retrieve the best chunks)         -+

The steps are the ones the assistant always had; the graph only makes them explicit nodes.
Everything the nodes call (model, embedder, vector-store search) is passed in as `Deps`, so tests can fake it.

State holds plain dicts so a checkpointer can store it. The finished conversation lives in `history`; it is only
extended by the last node, so a turn that fails halfway leaves the history exactly as it was.
"""
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from .profile import LeadProfile
from .retrieval import Retrieval


class AgentState(TypedDict, total=False):
    history: list[dict]       # finished turns: {"role": "user" | "assistant", "content": ...}
    message: str              # the lead's new message
    profile: dict | None      # LeadProfile as a dict (the intake answers), kept for the whole conversation
    plan: dict                # what `understand` decided: search_query, constraints, list_all
    retrieval: dict           # Retrieval as a dict
    reply: str


@dataclass
class Deps:
    embed: Callable
    llm: Callable
    options: dict             # {"departments": [...], "levels": [...]}
    store_dir: Path
    understand: Callable      # (history, llm, options, profile) -> plan
    catalogue: Callable       # (store_dir) -> list of course records
    format_catalogue: Callable
    retrieve: Callable        # (query, embed, constraints, store_dir=) -> Retrieval
    hidden_by_limits: Callable
    answer: Callable          # (history, retrieval, llm, profile) -> reply text


def build_graph(d: Deps, checkpointer: BaseCheckpointSaver | None = None):
    profile_of = lambda s: LeadProfile(**s["profile"]) if s.get("profile") else None
    turn_of = lambda s: [*s.get("history", []), {"role": "user", "content": s["message"]}]

    def understand_node(s: AgentState) -> dict:
        return {"plan": d.understand(turn_of(s), d.llm, d.options, profile_of(s))}

    def route(s: AgentState) -> str:
        # "show me everything": the search cap of 3 courses cannot answer that, so give the whole catalogue
        return "catalogue" if s["plan"].get("list_all") else "search"

    def catalogue_node(s: AgentState) -> dict:
        courses = d.catalogue(d.store_dir)
        retrieval = Retrieval(hits=[], catalogue=d.format_catalogue(courses))
        retrieval.total_courses = len(courses)
        return {"retrieval": asdict(retrieval)}

    def search_node(s: AgentState) -> dict:
        profile, plan = profile_of(s), s["plan"]
        courses = d.catalogue(d.store_dir)
        own = profile.constraints() if profile else {}
        constraints = {**own, **plan["constraints"]}          # what the lead says in the chat wins over the intake
        retrieval = d.retrieve(plan["search_query"], d.embed, constraints, store_dir=d.store_dir)
        if own:   # the intake limits hide courses silently, so find out what they hid for this question
            retrieval.note = d.hidden_by_limits(plan["search_query"], d.embed, constraints, retrieval.courses, d.store_dir)
        retrieval.total_courses = len(courses)
        return {"retrieval": asdict(retrieval)}

    def answer_node(s: AgentState) -> dict:
        turn = turn_of(s)
        reply = d.answer(turn, Retrieval(**s["retrieval"]), d.llm, profile_of(s))
        return {"reply": reply, "history": [*turn, {"role": "assistant", "content": reply}]}

    g = StateGraph(AgentState)
    g.add_node("understand", understand_node)
    g.add_node("catalogue", catalogue_node)
    g.add_node("search", search_node)
    g.add_node("answer", answer_node)
    g.add_edge(START, "understand")
    g.add_conditional_edges("understand", route, {"catalogue": "catalogue", "search": "search"})
    g.add_edge("catalogue", "answer")
    g.add_edge("search", "answer")
    g.add_edge("answer", END)
    return g.compile(checkpointer=checkpointer)
