import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from src.agent4.builder import build_document
from src.agent4.doc_types import get_spec
from src.agent4.graph import build_graph
from src.agent4.schemas import Document
from tests.agent4.helpers import COURSE, RecordingWriter, fake_text, req


def make_graph(writer=None):
    writer = writer or RecordingWriter()
    exported = []
    g = build_graph(
        generate=lambda course, r, existing, only, fb: build_document(get_spec(r.doc_type), course, r, writer,
                                                                      existing=existing, only=only, feedback=fb),
        export=lambda doc, approved: exported.append(approved) or "/tmp/x.pdf",
        checkpointer=InMemorySaver())
    return g, writer, exported


def start(g, doc_type="course_description", tid="t1"):
    cfg = {"configurable": {"thread_id": tid}}
    g.invoke({"course": COURSE.model_dump(mode="json"), "request": req(doc_type).model_dump(mode="json")}, cfg)
    return cfg


def decide(g, cfg, decision, doc=None, **kw):
    doc = doc or Document.model_validate(g.get_state(cfg).values["document"])
    g.invoke(Command(resume={"decision": decision, "document": doc.model_dump(mode="json"), **kw}), cfg)
    return g.get_state(cfg)


def test_graph_pauses_for_review_before_anything_is_exported():
    g, _, exported = make_graph()
    cfg = start(g)
    snap = g.get_state(cfg)
    assert snap.next == ("review",) and exported == []


def test_approve_exports_once():
    g, _, exported = make_graph()
    cfg = start(g)
    snap = decide(g, cfg, "approve")
    assert snap.values["status"] == "approved" and snap.values["pdf_path"] == "/tmp/x.pdf" and exported == [True]


def test_approve_is_blocked_while_a_section_has_warnings():
    g, w, exported = make_graph()
    cfg = start(g)
    doc = Document.model_validate(g.get_state(cfg).values["document"])
    doc.sections[1].body = "too short"
    snap = decide(g, cfg, "approve", doc)
    assert snap.next == ("review",) and snap.values["errors"] and exported == []


def test_regenerate_only_the_chosen_section_and_come_back_to_review():
    g, w, _ = make_graph()
    cfg = start(g, "participant_guide", "t2")
    n = len(w.calls)
    snap = decide(g, cfg, "regenerate", feedback="Friendlier", sections=[3])
    assert snap.next == ("review",) and len(w.calls) == n + 1 and w.calls[-1].feedback == "Friendlier"


def test_every_section_failing_ends_the_run_with_the_reason():
    def boom(_):
        raise RuntimeError("invalid api key")
    g, _, _ = make_graph(RecordingWriter(boom))
    cfg = start(g)
    v = g.get_state(cfg).values
    assert v["status"] == "failed" and "invalid api key" in v["errors"][0]
