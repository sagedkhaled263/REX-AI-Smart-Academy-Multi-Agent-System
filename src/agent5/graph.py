"""The approval workflow as a LangGraph graph:

    START -> draft -> review --(edit / refused approve)--> review
                        |------(regenerate)--------------> draft
                        |------(approve / reject)--------> END

`review` calls interrupt(): the graph STOPS there and its whole state is saved by the checkpointer (SQLite).
Nothing runs, and nothing can be sent, until a person resumes it with a decision. That is the spec's
'manual approval before sending or publishing', enforced by structure rather than by a button in the UI.

The model call lives in `draft`, NOT in `review`. When a graph resumes, the interrupted node runs again from
its first line, so anything slow or costly placed before interrupt() would be paid for twice.

State holds plain dicts (model_dump) instead of pydantic objects, so the checkpoint is plain JSON."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import config
from .review import edit_part, edit_strategy
from .schemas import Brief, Campaign, CourseFacts
from .writer import LLMCall, build_campaign, rewrite

DRAFTING, AWAITING, APPROVED, REJECTED = "drafting", "awaiting_approval", "approved", "rejected"


class State(TypedDict, total=False):
    brief: dict
    course: dict
    campaign: dict
    status: str
    route: str            # where to go after `review`: 'review' | 'draft' | 'end'
    regen: str | None     # what `draft` should (re)write: None/'all', 'strategy' or a channel key
    note: str             # a message for the reviewer: why the last action did not work
    reject_reason: str
    approved_at: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_graph(llm: LLMCall, checkpointer: Any, *, progress: Callable[[str], None] | None = None,
                max_attempts: int = config.MAX_ATTEMPTS, now: Callable[[], str] = _utc_now):
    say = progress or (lambda _msg: None)

    def draft(state: State) -> dict:
        brief, course = Brief.model_validate(state["brief"]), CourseFacts.model_validate(state["course"])
        target = state.get("regen")
        if target in (None, "all") or "campaign" not in state:
            campaign = build_campaign(brief, course, llm, max_attempts, on_progress=say)
        else:
            say(target)
            campaign = rewrite(Campaign.model_validate(state["campaign"]), target, llm, max_attempts)
        return {"campaign": campaign.model_dump(mode="json"), "status": AWAITING, "regen": None, "note": ""}

    def review(state: State) -> dict:
        campaign = Campaign.model_validate(state["campaign"])
        decision = interrupt({"campaign": state["campaign"], "problems": campaign.problems(),
                              "note": state.get("note", "")})                     # <- the graph stops here
        action = decision.get("action")
        try:
            if action == "approve":
                if not campaign.approvable:
                    n = len(campaign.problems())
                    return {"route": "review", "note": (
                        f"Cannot approve yet: {n} problem(s) remain. Edit the text or regenerate that part."
                        if n else "Cannot approve yet: part of the campaign is missing. Regenerate it.")}
                return {"route": "end", "status": APPROVED, "approved_at": now(), "note": ""}
            if action == "reject":
                return {"route": "end", "status": REJECTED, "reject_reason": str(decision.get("reason", "")).strip(),
                        "note": ""}
            if action == "regenerate":
                target = decision.get("target") or "all"
                if target not in {"all", "strategy"} | {c.channel for c in campaign.channels}:
                    raise ValueError(f"There is nothing called '{target}' in this campaign.")
                return {"route": "draft", "regen": target, "note": ""}
            if action == "edit":
                edited = edit_part(campaign, decision.get("channel", ""), int(decision.get("variation", 0)),
                                   decision.get("part", ""), decision.get("text", ""))
            elif action == "edit_strategy":
                edited = edit_strategy(campaign, decision.get("text", ""))
            else:
                raise ValueError(f"Unknown action '{action}'.")
        except (ValueError, TypeError) as exc:           # a bad request is a message for the reviewer, not a crash
            return {"route": "review", "note": str(exc)}
        return {"route": "review", "campaign": edited.model_dump(mode="json"), "note": ""}

    graph = StateGraph(State)
    graph.add_node("draft", draft)
    graph.add_node("review", review)
    graph.add_edge(START, "draft")
    graph.add_edge("draft", "review")
    graph.add_conditional_edges("review", lambda s: s["route"], {"review": "review", "draft": "draft", "end": END})
    return graph.compile(checkpointer=checkpointer)