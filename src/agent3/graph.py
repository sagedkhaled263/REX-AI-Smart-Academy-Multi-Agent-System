"""LangGraph workflow. State holds plain dicts (model_dump) so checkpoints serialize safely;
each node rebuilds Pydantic objects from them."""
from typing import Callable, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import config
from .alignment import Requirement
from .research import SearchUnavailable
from .schemas import AlignmentReport, Curriculum, CurriculumRequest, SourceRef
from .validators import validate_curriculum


class AgentState(TypedDict, total=False):
    request: dict            # CurriculumRequest as dict
    sources: list[dict]      # SourceRef dicts from web research
    requirements: list[dict] # framework requirements extracted from web sources (cached)
    curriculum: dict         # Curriculum as dict
    errors: list[str]        # validation errors fed to the next attempt
    attempts: int
    feedback: str | None     # reviewer's change request
    alignment: dict          # AlignmentReport as dict
    status: str              # draft | approved | failed
    pdf_path: str


def build_graph(
    research: Callable[[CurriculumRequest, str | None, list[SourceRef]], list[SourceRef]],
    generate: Callable[[CurriculumRequest, list[SourceRef], list[str], str | None, Curriculum | None], Curriculum],
    extract: Callable[[str | None, list[SourceRef]], list[Requirement]],
    align: Callable[[Curriculum, str | None, list[Requirement]], AlignmentReport],
    export: Callable[[Curriculum, AlignmentReport, CurriculumRequest, list[SourceRef]], str],
    checkpointer: BaseCheckpointSaver,
    max_attempts: int = config.MAX_GENERATION_ATTEMPTS,
):
    req_of = lambda s: CurriculumRequest.model_validate(s["request"])
    cur_of = lambda s: Curriculum.model_validate(s["curriculum"])
    src_of = lambda s: [SourceRef.model_validate(x) for x in s.get("sources", [])]

    def init_node(s: AgentState) -> dict:
        return {"attempts": 0, "errors": [], "status": "draft", "feedback": None,
                "sources": [], "requirements": []}

    def research_node(s: AgentState) -> dict:
        # Re-entered after "changes requested": existing sources keep their ids, new ones are appended.
        try:
            found = research(req_of(s), s.get("feedback"), src_of(s))
        except SearchUnavailable as exc:  # e.g. Tavily credits used up: say so, do not mislead
            return {"status": "failed", "errors": [str(exc)]}
        return {"sources": [x.model_dump(mode="json") for x in found], "attempts": 0, "errors": []}

    def after_research(s: AgentState) -> str:
        return "generate" if s.get("sources") and s.get("status") != "failed" else "no_sources"

    def no_sources_node(s: AgentState) -> dict:
        # We refuse to fall back on the model's own memory: the whole point is web evidence.
        default = ("No usable web sources were found. Check the search settings, the "
                   "approved-domain list, or rephrase the course title.")
        return {"status": "failed", "errors": s.get("errors") or [default]}

    def generate_node(s: AgentState) -> dict:
        previous = cur_of(s) if s.get("curriculum") else None
        cur = generate(req_of(s), src_of(s), s.get("errors", []), s.get("feedback"), previous)
        return {"curriculum": cur.model_dump(mode="json"), "attempts": s.get("attempts", 0) + 1}

    def validate_node(s: AgentState) -> dict:
        return {"errors": validate_curriculum(cur_of(s), req_of(s), {x.id for x in src_of(s)})}

    def after_validate(s: AgentState) -> str:
        if not s["errors"]:
            return "align"
        return "generate" if s["attempts"] < max_attempts else "failed"

    def failed_node(s: AgentState) -> dict:
        return {"status": "failed"}

    def align_node(s: AgentState) -> dict:
        framework = req_of(s).framework
        # Extract the framework's requirements once and reuse them in later review rounds, so the
        # checklist does not change under the reviewer's feet. Re-extract only if it is empty.
        reqs = [Requirement.model_validate(r) for r in s.get("requirements", [])]
        if not reqs:
            reqs = extract(framework, src_of(s))
        report = align(cur_of(s), framework, reqs)
        return {"requirements": [r.model_dump(mode="json") for r in reqs],
                "alignment": report.model_dump(mode="json")}

    def review_node(s: AgentState) -> dict:
        # interrupt() pauses the run and saves state. On resume, THIS NODE RUNS AGAIN FROM ITS
        # FIRST LINE and interrupt() returns the resume value, so code above it must be repeatable.
        decision = interrupt({"curriculum": s["curriculum"], "alignment": s["alignment"],
                              "sources": s["sources"]})
        if decision["decision"] == "approve":
            return {"status": "approved", "feedback": None}
        return {"feedback": decision["feedback"]}

    def after_review(s: AgentState) -> str:
        return "export" if s["status"] == "approved" else "research"

    def export_node(s: AgentState) -> dict:
        return {"pdf_path": export(cur_of(s), AlignmentReport.model_validate(s["alignment"]),
                                   req_of(s), src_of(s))}

    g = StateGraph(AgentState)
    for name, fn in [("init", init_node), ("research", research_node), ("no_sources", no_sources_node),
                     ("generate", generate_node), ("validate", validate_node), ("failed", failed_node),
                     ("align", align_node), ("review", review_node), ("export", export_node)]:
        g.add_node(name, fn)
    g.add_edge(START, "init")
    g.add_edge("init", "research")
    g.add_conditional_edges("research", after_research, {"generate": "generate", "no_sources": "no_sources"})
    g.add_edge("no_sources", END)
    g.add_edge("generate", "validate")
    g.add_conditional_edges("validate", after_validate,
                            {"align": "align", "generate": "generate", "failed": "failed"})
    g.add_edge("failed", END)
    g.add_edge("align", "review")
    g.add_conditional_edges("review", after_review, {"export": "export", "research": "research"})
    g.add_edge("export", END)
    return g.compile(checkpointer=checkpointer)