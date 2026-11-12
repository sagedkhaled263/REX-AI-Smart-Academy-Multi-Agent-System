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
from .retrieval import Retrieval, limits_summary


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
    select_related: Callable | None = None   # (request, candidate ids, course records, llm) -> related ids | None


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
        exclude = plan.get("exclude") or []
        if exclude:
            constraints["exclude_course_ids"] = exclude
        request = f"{plan['search_query']} (the lead wrote: {turn_of(s)[-1]['content']})"
        select = (lambda ids, blurbs=None: d.select_related(request, ids, courses, d.llm, blurbs)) if d.select_related else None
        retrieval = d.retrieve(plan["search_query"], d.embed, constraints, store_dir=d.store_dir, select=select)
        if constraints:   # limits from the intake OR from the chat hide courses silently: find out what they hid
            hidden = d.hidden_by_limits(plan["search_query"], d.embed, constraints, retrieval.courses, d.store_dir)
            retrieval.note = "\n\n".join(x for x in (hidden, limits_summary(courses, constraints, retrieval.courses)) if x)
        retrieval.total_courses = len(courses)
        if retrieval.dropped:
            retrieval.note = ("CONTEXT holds only the courses judged related to the question; the other candidates were judged unrelated "
                              "and must not be added to fill the answer. If CONTEXT is empty, say plainly that no course about this topic was "
                              "found; do not blame the lead's budget, level or hours for that unless a note below says courses were hidden by "
                              "them. If a list of courses that meet the lead's limits is given below, you may offer them as fitting the limits."
                              + (("\n\n" + retrieval.note) if retrieval.note else ""))
        if exclude:
            retrieval.note = (f"The lead asked for OTHER courses. {', '.join(exclude)} were already recommended and are left out of CONTEXT. "
                              "Recommend from CONTEXT only the courses that really fit what the lead wants; if few fit, say these are the "
                              "next closest and that the earlier ones remain the best match. Never present them as all the academy's courses."
                              + (("\n\n" + retrieval.note) if retrieval.note else ""))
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
