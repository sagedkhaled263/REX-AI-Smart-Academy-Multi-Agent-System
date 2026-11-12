"""The orchestrator against the REAL Agent 3, 4 and 5 services and graphs. Only the model calls, web search and
PDF rendering are faked. Agent 3 is backed by a real SQLite file, so the orchestrator reads the approved curriculum
exactly the way it does in production (Agent 4's `list_agent3_history`)."""
import sqlite3
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from src.agent4.history import list_agent3_history
from src.agent5 import courses
from src.agent5.intake import build_intake as intake5
from src.agent5.service import MarketingService
from src.agent3.intake import build_intake as intake3
from src.agent4.intake import build_intake as intake4
from src.orchestrator.agents import Agents, Lazy
from src.orchestrator.router import make_classifier
from src.orchestrator.service import OrchestratorService
from tests.agent3.helpers import make_cur
from tests.agent3.test_graph import make_service as make_agent3
from tests.agent4.test_service import make_service as make_agent4
from tests.agent5.helpers import fmt
from tests.agent5.test_service import Model

# Campaign text that only uses facts of the course below (20 hours, 2 modules, ISTQB): Agent 5 checks numbers.
GOOD_WHATSAPP = fmt("BODY", ["Learn software testing in 20 hours with hands-on practice, built for junior QA engineers.",
                            "New to testing? Build practical skills across 2 modules.",
                            "Start a QA career with a practical course aligned with ISTQB Foundation Level."])


def real_orchestrator(tmp_path, whatsapp=GOOD_WHATSAPP):
    pdf = Path("/tmp/x.pdf")
    pdf.write_bytes(b"%PDF")                                    # the fakes' "exported" file
    db = tmp_path / "agent3.sqlite"
    a3, _ = make_agent3([make_cur()], saver=SqliteSaver(sqlite3.connect(db, check_same_thread=False)))
    history = lambda: list_agent3_history(db)
    a5 = MarketingService(Model(whatsapp), InMemorySaver(), course_lookup=lambda cid: courses.get_course(cid, list_fn=history),
                          now=lambda: "2026-11-02T10:00:00+00:00")
    agents = Agents(chat=Lazy.of(None), tenders=Lazy.of(None), curriculum=Lazy.of(a3, "Agent 3"),
                    documents=Lazy.of(make_agent4(), "Agent 4"), marketing=Lazy.of(a5, "Agent 5"), history=history,
                    intake_curriculum=intake3, intake_document=intake4, intake_marketing=intake5,
                    marketing_options=lambda hist: courses.course_options(lambda: hist), marketing_pdf=lambda snap: str(pdf))
    return OrchestratorService(agents, make_classifier()), a3, a5


def feed(service, answers):
    reply = None
    for a in answers:
        reply = service.handle("s1", "admin", a)
    return reply


def test_curriculum_then_campaign_with_the_real_agents(tmp_path):
    service, a3, a5 = real_orchestrator(tmp_path)
    service.handle("s1", "admin", "create a curriculum for Software Testing")
    r = feed(service, ["junior QA engineers", "1", "Write test cases", "done", "20", "skip", "skip", "skip", "skip", "yes"])
    assert r.waiting[0].agent == "curriculum" and "Draft curriculum ready" in r.text
    thread = r.waiting[0].thread_id
    assert a3.get(thread).status == "in_review"

    assert service.handle("s1", "admin", "approve").artifacts                      # the real Agent 3 approved it
    assert a3.get(thread).status == "approved"

    r = service.handle("s1", "admin", "create a WhatsApp campaign")
    assert "Using the curriculum you just approved" in r.text and "Which approved course" not in r.text
    r = feed(service, ["Newly hired nurses", "3", "skip", "skip", "skip", "1", "yes"])      # audience, objective, optionals, language
    assert "Campaign draft ready" in r.text and r.waiting[0].agent == "marketing"
    snap = a5.snapshot(r.waiting[0].thread_id)
    assert snap.status == "awaiting_approval" and snap.campaign.course.course_id == thread   # built from THIS curriculum

    r = service.handle("s1", "admin", "approve")
    assert "Campaign approved" in r.text and r.waiting == [] and r.artifacts
    assert a5.snapshot(snap.thread_id).status == "approved"


def test_curriculum_then_document_with_the_real_agents(tmp_path):
    service, a3, _ = real_orchestrator(tmp_path)
    service.handle("s1", "admin", "create a curriculum for Software Testing")
    feed(service, ["junior QA engineers", "1", "Write test cases", "done", "20", "skip", "skip", "skip", "skip", "yes", "approve"])
    r = service.handle("s1", "admin", "write a participant guide")
    assert "Using the curriculum you just approved" in r.text and "Which document type" not in r.text
    r = feed(service, ["Prospective participants", "1", "skip", "yes"])
    assert "Draft document ready" in r.text and r.waiting[0].agent == "document"
    assert "Participant Guide" in r.text
    r = service.handle("s1", "admin", "approve")
    assert "Document approved" in r.text and r.waiting == [] and [a.label for a in r.artifacts] == ["Approved document (PDF)"]


def test_changes_regenerate_the_real_curriculum_and_stay_in_review(tmp_path):
    service, a3, _ = real_orchestrator(tmp_path)
    service.handle("s1", "admin", "create a curriculum for Software Testing")
    r = feed(service, ["junior QA engineers", "1", "Write test cases", "done", "20", "skip", "skip", "skip", "skip", "yes"])
    thread = r.waiting[0].thread_id
    r = service.handle("s1", "admin", "change module 2 to include more labs")
    assert r.waiting[0].thread_id == thread and a3.get(thread).status == "in_review"
    assert a3.research_calls[-1] == "change module 2 to include more labs"            # the feedback reached Agent 3's research step


def test_a_curriculum_left_in_review_is_listed_again_after_a_restart(tmp_path):
    service, a3, _ = real_orchestrator(tmp_path)
    service.handle("s1", "admin", "create a curriculum for Software Testing")
    feed(service, ["junior QA engineers", "1", "Write test cases", "done", "20", "skip", "skip", "skip", "skip", "yes"])
    fresh = OrchestratorService(service.agents, make_classifier())                     # a new process: no memory of the chat
    r = fresh.handle("new-session", "admin", "what's waiting for me?")
    assert "Waiting for your decision" in r.text and [j.agent for j in r.waiting] == ["curriculum"]


def test_the_real_agent_5_can_refuse_and_the_admin_is_told_why(tmp_path):
    from tests.agent5.helpers import WA_ANSWER            # talks about "30 hours" but this course has 20: Agent 5 must refuse
    service, a3, a5 = real_orchestrator(tmp_path, whatsapp=WA_ANSWER)
    service.handle("s1", "admin", "create a curriculum for Software Testing")
    feed(service, ["junior QA engineers", "1", "Write test cases", "done", "20", "skip", "skip", "skip", "skip", "yes", "approve"])
    service.handle("s1", "admin", "create a WhatsApp campaign")
    r = feed(service, ["Newly hired nurses", "3", "skip", "skip", "skip", "1", "yes"])
    assert "cannot be approved yet" in r.text and "not in the course facts" in r.text            # said when the draft arrives
    thread = r.waiting[0].thread_id
    r = service.handle("s1", "admin", "approve")
    assert "I cannot approve it yet" in r.text and [j.agent for j in r.waiting] == ["marketing"] and r.artifacts == []
    assert a5.snapshot(thread).status == "awaiting_approval"                                      # nothing was approved
