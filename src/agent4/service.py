"""Public interface of Agent 4: what the UI and the orchestrator call."""
from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Callable

from langgraph.types import Command

from . import config
from .builder import build_document
from .doc_types import SPECS, get_spec
from .emailer import parse_recipients, send_pdf
from .graph import build_graph
from .render import export_pdf
from .schemas import Agent4Response, CourseInfo, DocRequest, Document

SendFn = Callable[[list[str], str, str, str], None]


class Agent4Service:
    def __init__(self, graph, send_fn: SendFn = send_pdf):
        self.graph = graph
        self.send_fn = send_fn

    @staticmethod
    def _cfg(thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}}

    def _values(self, thread_id: str):
        snap = self.graph.get_state(self._cfg(thread_id))
        if not snap.values:
            raise KeyError(f"Unknown thread_id: {thread_id}")
        return snap

    def _response(self, thread_id: str) -> Agent4Response:
        snap = self._values(thread_id)
        v = snap.values
        status = "in_review" if snap.next else v.get("status", "draft")
        return Agent4Response(
            thread_id=thread_id, status=status, errors=v.get("errors", []), pdf_path=v.get("pdf_path"),
            document=Document.model_validate(v["document"]) if v.get("document") else None)

    def start(self, course: CourseInfo, request: DocRequest, thread_id: str | None = None) -> Agent4Response:
        get_spec(request.doc_type)                                   # unknown type -> ValueError
        if request.template_id not in config.TEMPLATES:
            raise ValueError(f"Unknown template '{request.template_id}'. Available: {config.TEMPLATES}")
        thread_id = thread_id or uuid.uuid4().hex
        self.graph.invoke({"course": course.model_dump(mode="json"), "request": request.model_dump(mode="json")},
                          self._cfg(thread_id))
        return self._response(thread_id)

    def review(self, thread_id: str, document: Document, approve: bool, feedback: str | None = None,
               sections: list[int] | None = None) -> Agent4Response:
        """document: the document as the reviewer left it (with their edits)."""
        if not approve and not (feedback or "").strip() and not sections:
            raise ValueError("Regenerating needs feedback text or at least one selected section.")
        decision = {"decision": "approve" if approve else "regenerate", "document": document.model_dump(mode="json"),
                    "feedback": feedback, "sections": sections}
        self.graph.invoke(Command(resume=decision), self._cfg(thread_id))
        return self._response(thread_id)

    def get(self, thread_id: str) -> Agent4Response:
        return self._response(thread_id)

    def preview_pdf(self, thread_id: str, document: Document | None = None) -> str:
        """DRAFT-watermarked PDF of the current (or the given, edited) document."""
        doc = document or self._response(thread_id).document
        return export_pdf(doc, approved=False)

    def email_approved(self, thread_id: str, recipients_text: str, message: str = "") -> list[str]:
        r = self._response(thread_id)
        if r.status != "approved" or not r.pdf_path or not Path(r.pdf_path).exists():
            raise ValueError("Only an approved document can be emailed.")
        recipients = parse_recipients(recipients_text)
        body = message.strip() or "Please find the approved document attached."
        self.send_fn(recipients, r.document.title, body, r.pdf_path)
        return recipients


def doc_type_options() -> list[tuple[str, dict, bool]]:
    return [(s.key, s.name, s.mvp) for s in SPECS]


def build_default_service() -> Agent4Service:
    """Wires the real dependencies. Needs GROQ_API_KEY (email needs SMTP_* only when used)."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    from .llm import make_llm, make_section_writer

    writer = make_section_writer(make_llm())
    config.CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    saver = SqliteSaver(sqlite3.connect(config.CHECKPOINT_DB, check_same_thread=False))
    graph = build_graph(
        generate=lambda course, req, existing, only, fb: build_document(
            get_spec(req.doc_type), course, req, writer, existing=existing, only=only, feedback=fb),
        export=lambda doc, approved: export_pdf(doc, approved=approved),
        checkpointer=saver)
    return Agent4Service(graph)


def run(course: CourseInfo, request: DocRequest) -> Agent4Response:
    """Orchestrator contract: returns a draft waiting for review."""
    return build_default_service().start(course, request)
