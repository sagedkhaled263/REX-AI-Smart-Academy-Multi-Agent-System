import sqlite3

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from src.agent3.alignment import Judgement, Requirement, build_report
from src.agent3.graph import build_graph
from src.agent3.research import SearchUnavailable
from src.agent3.schemas import AlignmentStatus
from src.agent3.service import Agent3Service
from tests.agent3.helpers import FW_TEXT, REQ, make_cur, src

REQS = [Requirement(text="A", source_id="S2", quote="q" * 12)]


def make_service(gens, saver=None, sources=None, research_error=None):
    calls, research_calls, extract_calls = [], [], []
    pool = [src(1), src(2, "framework", FW_TEXT)] if sources is None else sources

    def research(req, feedback, existing):
        research_calls.append(feedback)
        if research_error:
            raise research_error
        return pool

    def generate(req, srcs, errors, feedback, prev):
        calls.append({"errors": list(errors), "feedback": feedback, "had_prev": prev is not None})
        return gens[min(len(calls), len(gens)) - 1]

    def extract(framework, srcs):
        extract_calls.append(framework)
        return REQS

    j = [Judgement(index=0, status=AlignmentStatus.COVERED, evidence="M1", note="n")]
    g = build_graph(research, generate, extract, lambda c, f, reqs: build_report(f, reqs, j, c),
                    lambda c, a, r, s: "/tmp/x.pdf", saver or InMemorySaver(), max_attempts=3)
    svc = Agent3Service(g)
    svc.research_calls, svc.extract_calls = research_calls, extract_calls
    return svc, calls


def test_retry_then_review_then_changes_then_approve():
    svc, calls = make_service([make_cur(h2=8), make_cur()])
    r = svc.start(REQ)
    assert r.status == "in_review" and len(calls) == 2
    assert "add up to 18" in calls[1]["errors"][0]            # retry saw the validation error
    r = svc.review(r.thread_id, approve=False, feedback="add more labs")
    assert r.status == "in_review" and calls[-1]["feedback"] == "add more labs" and calls[-1]["had_prev"]
    assert svc.research_calls == [None, "add more labs"]      # feedback triggers a new web search
    assert svc.extract_calls == ["ISTQB Foundation Level"]     # requirements extracted once, then cached
    r = svc.review(r.thread_id, approve=True)
    assert r.status == "approved" and r.pdf_path == "/tmp/x.pdf" and r.sources


def test_no_web_sources_fails_instead_of_using_model_memory():
    svc, calls = make_service([make_cur()], sources=[])
    r = svc.start(REQ)
    assert r.status == "failed" and calls == [] and "No usable web sources" in r.errors[0]


def test_search_outage_is_reported_as_such():
    svc, calls = make_service([make_cur()], research_error=SearchUnavailable("All 5 web searches failed: no credits"))
    r = svc.start(REQ)
    assert r.status == "failed" and calls == [] and "no credits" in r.errors[0]


def test_fails_after_max_attempts():
    svc, calls = make_service([make_cur(h2=1)])
    r = svc.start(REQ)
    assert r.status == "failed" and len(calls) == 3 and r.errors


def test_changes_need_feedback():
    svc, _ = make_service([make_cur()])
    r = svc.start(REQ)
    with pytest.raises(ValueError):
        svc.review(r.thread_id, approve=False, feedback="  ")


def test_state_survives_restart_with_sqlite(tmp_path):
    from langgraph.checkpoint.sqlite import SqliteSaver
    db = tmp_path / "ck.sqlite"
    svc, _ = make_service([make_cur()], SqliteSaver(sqlite3.connect(db, check_same_thread=False)))
    tid = svc.start(REQ).thread_id
    svc2, _ = make_service([make_cur()], SqliteSaver(sqlite3.connect(db, check_same_thread=False)))  # "new process"
    assert svc2.get(tid).status == "in_review"
    assert svc2.review(tid, approve=True).status == "approved"