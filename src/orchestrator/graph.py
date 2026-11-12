"""LangGraph workflow of the orchestrator (the same pattern as the five agents).

    decide -+-> chat        Agent 1        course questions (always, for a lead)
            +-> tenders     Agent 2        tender search
            +-> flow        Agents 3-5     the admin is answering the questions of a request
            +-> start_flow  Agents 3-5     a new curriculum / document / campaign request
            +-> review                     approve a draft, or ask for changes
            +-> status                      what is waiting
            +-> meta                        help, cancel, "not sure"
              (every branch ends the turn)

`decide` is where the routing happens. A lead never gets past Agent 1. For an admin, an unfinished set of
questions has priority, otherwise the router (model + keyword rules) picks the branch.
The model only suggests; the branch is chosen here, in code.
"""
from __future__ import annotations

from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from .actions import Actions
from .router import Classify, Context
from .schemas import Plan, Reply
from .session import Session

ROUTE = {"course_chat": "chat", "tender_search": "tenders", "curriculum": "start_flow", "document": "start_flow",
         "marketing": "start_flow", "approve": "review", "changes": "review", "answer": "flow", "usable_courses": "courses", "status": "status",
         "cancel": "meta", "help": "meta", "unclear": "meta"}


class State(TypedDict, total=False):
    session: Session            # the live conversation (kept in memory by the service, so no checkpointer here)
    role: str                   # "admin" | "lead"
    message: str
    plan: Plan
    route: str
    reply: Reply
    side: bool                  # a side question answered while a request is in progress: remind the admin afterwards


def build_graph(actions: Actions, classify: Classify):
    def decide(s: State) -> dict:
        session = s["session"]
        if s["role"] != "admin":
            return {"route": "chat", "plan": Plan(intent="course_chat")}      # a lead can only ever reach Agent 1
        flow = session.flow
        if flow is not None and actions.is_answer(session, s["message"]):
            return {"route": "flow", "plan": Plan()}              # a number, an option, skip, yes ...: no need to ask the model
        ctx = Context(waiting=list(session.jobs), offer=(session.offer or {}).get("title"), recent=list(session.recent))
        if flow is not None:
            ctx.asking, ctx.asking_agent = actions.current_question(session), flow.agent
        plan = classify(s["message"], ctx)
        if flow is not None:
            if plan.intent in ("unclear", "approve", "changes", "answer") or plan.intent == flow.agent:
                return {"route": "flow", "plan": Plan()}          # the safe default is to treat it as an answer
            return {"route": ROUTE[plan.intent], "plan": plan,
                    "side": plan.intent in ("course_chat", "usable_courses", "tender_search", "status", "help")}
        return {"route": ROUTE[plan.intent], "plan": plan}

    def node(fn):
        def run(s: State) -> dict:
            reply = fn(s)
            if s.get("side") and s["session"].flow is not None:
                reply = actions.remind(s["session"], reply)
            return {"reply": reply}
        return run

    g = StateGraph(State)
    g.add_node("decide", decide)
    g.add_node("chat", node(lambda s: actions.chat(s["session"], s["message"])))
    g.add_node("tenders", node(lambda s: actions.tenders(s["session"], s["plan"])))
    g.add_node("flow", node(lambda s: actions.continue_flow(s["session"], s["message"])))
    g.add_node("start_flow", node(lambda s: actions.start_flow(s["session"], s["plan"])))
    g.add_node("review", node(lambda s: actions.review(s["session"], s["plan"], s["message"], s["plan"].intent == "approve")))
    g.add_node("courses", node(lambda s: actions.usable_courses(s["session"])))
    g.add_node("status", node(lambda s: actions.status(s["session"])))
    g.add_node("meta", node(lambda s: actions.meta(s["session"], s["plan"].intent)))
    g.add_edge(START, "decide")
    branches = ["chat", "tenders", "flow", "start_flow", "review", "courses", "status", "meta"]
    g.add_conditional_edges("decide", lambda s: s["route"], {b: b for b in branches})
    for b in branches:
        g.add_edge(b, END)
    return g.compile()
