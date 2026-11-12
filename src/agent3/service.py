"""Public interface of Agent 3: what the orchestrator and the UI call."""
from __future__ import annotations

import sqlite3
import uuid

from langgraph.types import Command

from . import config
from .graph import build_graph
from .pdf_export import export_pdf
from .schemas import Agent3Response, AlignmentReport, Curriculum, CurriculumRequest, SourceRef


class Agent3Service:
    def __init__(self, graph):
        self.graph = graph

    @staticmethod
    def _cfg(thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}}  # one thread = one curriculum's whole life

    def _response(self, thread_id: str) -> Agent3Response:
        snap = self.graph.get_state(self._cfg(thread_id))
        v = snap.values
        if not v:
            raise KeyError(f"Unknown thread_id: {thread_id}")
        status = "in_review" if snap.next else v.get("status", "draft")
        return Agent3Response(
            thread_id=thread_id, status=status,
            curriculum=Curriculum.model_validate(v["curriculum"]) if v.get("curriculum") else None,
            alignment=AlignmentReport.model_validate(v["alignment"]) if v.get("alignment") else None,
            errors=v.get("errors", []) if status == "failed" else [],
            pdf_path=v.get("pdf_path"),
            sources=[SourceRef.model_validate(x) for x in v.get("sources", [])],
        )

    def start(self, request: CurriculumRequest, thread_id: str | None = None) -> Agent3Response:
        thread_id = thread_id or uuid.uuid4().hex
        self.graph.invoke({"request": request.model_dump(mode="json")}, self._cfg(thread_id))
        return self._response(thread_id)

    def review(self, thread_id: str, approve: bool, feedback: str | None = None) -> Agent3Response:
        if not approve and not (feedback or "").strip():
            raise ValueError("Requesting changes needs feedback text.")
        decision = {"decision": "approve"} if approve else {"decision": "changes", "feedback": feedback}
        self.graph.invoke(Command(resume=decision), self._cfg(thread_id))
        return self._response(thread_id)

    def get(self, thread_id: str) -> Agent3Response:
        return self._response(thread_id)

    def preview_pdf(self, thread_id: str) -> str:
        """Watermarked DRAFT pdf while the curriculum is still under review."""
        v = self.graph.get_state(self._cfg(thread_id)).values
        return export_pdf(Curriculum.model_validate(v["curriculum"]),
                          AlignmentReport.model_validate(v["alignment"]),
                          CurriculumRequest.model_validate(v["request"]),
                          [SourceRef.model_validate(x) for x in v.get("sources", [])], approved=False)


def build_default_service() -> Agent3Service:
    """Wires the real dependencies. Needs GROQ_API_KEY and TAVILY_API_KEY."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    from .llm import make_aligner, make_extractor, make_generator, make_llm
    from .research import make_tavily_search, research

    llm = make_llm()
    search_fn = make_tavily_search()
    config.CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    saver = SqliteSaver(sqlite3.connect(config.CHECKPOINT_DB, check_same_thread=False))
    graph = build_graph(
        research=lambda req, fb, existing: research(req, search_fn, fb, existing),
        generate=make_generator(llm),
        extract=make_extractor(llm),
        align=make_aligner(llm),
        export=lambda cur, al, req, src: export_pdf(cur, al, req, src, approved=True),
        checkpointer=saver,
    )
    return Agent3Service(graph)


def run(request: CurriculumRequest) -> Agent3Response:
    """Orchestrator contract: run(request) -> response. Returns a draft waiting for review."""
    return build_default_service().start(request)