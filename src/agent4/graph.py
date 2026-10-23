"""LangGraph workflow for Agent 4.

    init -> generate -> review (pause) -+-> approve (valid) -> export -> END
                ^                       +-> approve (still has problems) -> review
                +-----------------------+-> regenerate (feedback / chosen sections)
"""
from typing import Callable, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .builder import revalidate
from .doc_types import get_spec
from .schemas import CourseInfo, DocRequest, Document


class AgentState(TypedDict, total=False):
    course: dict
    request: dict
    document: dict
    errors: list[str]
    feedback: str | None
    regen: list[int] | None      # section indexes to rewrite; None = all generated sections
    next_step: str               # set by the review node: export | generate | review
    status: str                  # draft | approved | failed
    pdf_path: str


def build_graph(
    generate: Callable[[CourseInfo, DocRequest, Document | None, set[int] | None, str | None], Document],
    export: Callable[[Document, bool], str],
    checkpointer: BaseCheckpointSaver,
):
    course_of = lambda s: CourseInfo.model_validate(s["course"])
    req_of = lambda s: DocRequest.model_validate(s["request"])

    def init_node(s: AgentState) -> dict:
        return {"errors": [], "feedback": None, "regen": None, "status": "draft", "next_step": "generate"}

    def generate_node(s: AgentState) -> dict:
        existing = Document.model_validate(s["document"]) if s.get("document") else None
        only = set(s["regen"]) if s.get("regen") is not None else None
        doc = generate(course_of(s), req_of(s), existing, only, s.get("feedback"))
        generated = [x for x in doc.sections if x.origin != "code"]
        if generated and all(x.warnings and x.warnings[0].startswith("Generation failed") for x in generated):
            reasons = sorted({x.warnings[0] for x in generated})
            return {"status": "failed", "errors": reasons, "document": doc.model_dump(mode="json")}
        return {"document": doc.model_dump(mode="json"), "errors": [], "feedback": None, "regen": None}

    def after_generate(s: AgentState) -> str:
        return END if s.get("status") == "failed" else "review"

    def review_node(s: AgentState) -> dict:
        # interrupt() pauses the run; on resume this node runs again from its first line.
        decision = interrupt({"document": s["document"]})
        previous = Document.model_validate(s["document"])
        edited = Document.model_validate(decision["document"])
        if len(edited.sections) != len(previous.sections):
            raise ValueError("The edited document does not match the template.")
        marked = [n.model_copy(update={"origin": "edited" if n.origin != "code" and n.body.strip() != p.body.strip()
                                       else p.origin}) for n, p in zip(edited.sections, previous.sections)]
        doc = revalidate(edited.model_copy(update={"sections": marked}),
                         get_spec(previous.doc_type), course_of(s))
        out = {"document": doc.model_dump(mode="json")}
        if decision["decision"] == "approve":
            problems = [f"{x.heading}: {w}" for x in doc.sections for w in x.warnings]
            if problems:      # code disposes: cannot approve a document that fails the checks
                return {**out, "errors": problems, "next_step": "review"}
            return {**out, "errors": [], "status": "approved", "next_step": "export"}
        return {**out, "errors": [], "feedback": decision.get("feedback"), "regen": decision.get("sections"),
                "next_step": "generate"}

    def export_node(s: AgentState) -> dict:
        return {"pdf_path": export(Document.model_validate(s["document"]), True)}

    g = StateGraph(AgentState)
    g.add_node("init", init_node)
    g.add_node("generate", generate_node)
    g.add_node("review", review_node)
    g.add_node("export", export_node)
    g.add_edge(START, "init")
    g.add_edge("init", "generate")
    g.add_conditional_edges("generate", after_generate, {"review": "review", END: END})
    g.add_conditional_edges("review", lambda s: s["next_step"],
                            {"export": "export", "generate": "generate", "review": "review"})
    g.add_edge("export", END)
    return g.compile(checkpointer=checkpointer)
