"""Fake agents for the orchestrator tests. They return the agents' REAL data models, so a driver that reads a
wrong attribute fails here. Nothing calls a model, a search or the network."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from src.agent2.schemas import RunReport, Status, Tender
from src.agent3.schemas import (Agent3Response, AlignmentItem, AlignmentReport, AlignmentStatus, Curriculum, Module,
                                SourceRef)
from src.agent4.history import Agent3Record
from src.agent4.schemas import Agent4Response, Document, Section
from src.agent5.schemas import Brief, Campaign, ChannelContent, CourseFacts, Strategy, Variation
from src.agent5.service import Snapshot
from src.orchestrator.agents import Agents, Lazy
from src.orchestrator.router import make_classifier
from src.orchestrator.service import OrchestratorService


def curriculum(title="Medical Coding Fundamentals") -> Curriculum:
    mods = [Module(title="Introduction", hours=4, topics=["a"], practical_exercise="x", covers_outcomes=[0], source_ids=["S1"]),
            Module(title="ICD-10 basics", hours=6, topics=["b"], practical_exercise="y", covers_outcomes=[0], source_ids=["S1"])]
    return Curriculum(title=title, objectives=["o"], target_audience="nurses", prerequisites=[], learning_outcomes=["l"],
                      modules=mods, assessments=[], capstone_project="cap")


def agent3_response(thread_id, status="in_review", title="Medical Coding Fundamentals", pdf=None) -> Agent3Response:
    al = AlignmentReport(framework="AHIMA", items=[
        AlignmentItem(requirement="r1", status=AlignmentStatus.COVERED, evidence="Introduction", note="", source="S1", quote="q"),
        AlignmentItem(requirement="Audit skills", status=AlignmentStatus.MISSING, evidence=None, note="", source="S1", quote="q")])
    source = SourceRef(id="S1", kind="topic", title="ICD-10 overview", url="https://example.org/icd",
                       snippet="text", retrieved_at="2026-11-02")
    return Agent3Response(thread_id=thread_id, status=status, curriculum=curriculum(title), alignment=al, pdf_path=pdf,
                          sources=[source])


class FakeChat:
    def __init__(self): self.calls = []
    def chat(self, thread_id, message, profile=None):
        self.calls.append((thread_id, message))
        return SimpleNamespace(reply=f"REX: about '{message}'", courses=["AA-001"])


class FakeTenders:
    def __init__(self): self.calls = []
    def search(self, prefs, rescan=False, progress=None):
        self.calls.append(prefs)
        t = Tender(title="IT Training Services", organization="Ministry X", country="Egypt", deadline=date(2026, 12, 1),
                   eligibility="Not stated", category="Software and IT Training", submission_url="https://portal.org/t1",
                   summary="s", qualification="possible", status=Status.FLAGGED, fingerprint="fp", discovered_at="2026-11-02", query="q")
        return RunReport(searched=10, analyzed=4, new=[t], scope=prefs.describe())


class FakeCurriculum:
    def __init__(self, pdf): self.requests, self.reviews, self.pdf = [], [], pdf
    def start(self, request, thread_id=None):
        self.requests.append(request)
        return agent3_response("c1", title=request.course_title)
    def review(self, thread_id, approve, feedback=None):
        self.reviews.append((thread_id, approve, feedback))
        if approve:
            return agent3_response(thread_id, "approved", pdf=self.pdf)
        return agent3_response(thread_id, title="Medical Coding Fundamentals (revised)")


class FakeDocuments:
    def __init__(self, pdf): self.started, self.reviews, self.pdf = [], [], pdf
    def _doc(self, course_title):
        return Document(title=f"Participant Guide: {course_title}", type_name="Participant Guide", course_title=course_title,
                        doc_type="participant_guide", language="ar", sections=[Section(key="s1", heading="Welcome", body="b"),
                                                                                  Section(key="s2", heading="Schedule", body="b")])
    def start(self, course, request, thread_id=None):
        self.started.append((course, request))
        return Agent4Response(thread_id="d1", status="in_review", document=self._doc(course.title))
    def get(self, thread_id): return Agent4Response(thread_id=thread_id, status="in_review", document=self._doc("Medical Coding Fundamentals"))
    def review(self, thread_id, document, approve, feedback=None, sections=None):
        self.reviews.append((thread_id, approve, feedback))
        if approve:
            return Agent4Response(thread_id=thread_id, status="approved", document=document, pdf_path=self.pdf)
        return Agent4Response(thread_id=thread_id, status="in_review", document=document)


class FakeMarketing:
    def __init__(self, refuse=False): self.briefs, self.calls, self.refuse = [], [], refuse
    def _campaign(self, brief, warnings=()):
        course = CourseFacts(course_id=brief.course_id, title="Medical Coding Fundamentals", total_hours=10, approved=True)
        return Campaign(brief=brief, course=course, strategy=Strategy(text="Reach nurses."),
                        channels=[ChannelContent(channel="linkedin", variations=[Variation(parts={"POST": "p"}, warnings=list(warnings))])])
    def start(self, brief, thread_id=None, on_progress=None):
        self.briefs.append(brief)
        camp = self._campaign(brief)
        return Snapshot(thread_id="m1", status="awaiting_approval", campaign=camp, problems=camp.problems())
    def approve(self, thread_id):
        self.calls.append("approve")
        camp = self._campaign(self.briefs[-1], ["too long"] if self.refuse else [])
        status = "awaiting_approval" if self.refuse else "approved"
        return Snapshot(thread_id=thread_id, status=status, campaign=camp, approved_at="2026-11-02",
                        note="Fix the problems first." if self.refuse else "", problems=camp.problems())
    def regenerate(self, thread_id, target="all", on_progress=None):
        self.calls.append(f"regenerate:{target}")
        camp = self._campaign(self.briefs[-1])
        return Snapshot(thread_id=thread_id, status="awaiting_approval", campaign=camp, problems=camp.problems())
    def reject(self, thread_id, reason=""):
        self.calls.append("reject")
        return Snapshot(thread_id=thread_id, status="rejected")
    def recent(self): return []


class World:
    """All fakes together with the real intake flows, and an orchestrator built on them."""
    def __init__(self, tmp_path, records=None, refuse_marketing=False, classify=None, unavailable=()):
        self.pdf = tmp_path / "approved.pdf"
        self.pdf.write_bytes(b"%PDF")
        self.chat, self.tenders = FakeChat(), FakeTenders()
        self.curriculum, self.documents, self.marketing = FakeCurriculum(str(self.pdf)), FakeDocuments(str(self.pdf)), FakeMarketing(refuse_marketing)
        self.records = records if records is not None else []

        def lazy(obj, name):
            if name in unavailable:
                def boom(): raise RuntimeError("GROQ_API_KEY is not set")
                return Lazy(boom, name)
            return Lazy.of(obj, name)
        from src.agent3.intake import build_intake as intake3
        from src.agent4.intake import build_intake as intake4
        from src.agent5.intake import build_intake as intake5
        from src.agent5.courses import course_options
        agents = Agents(chat=lazy(self.chat, "Agent 1"), tenders=lazy(self.tenders, "Agent 2"),
                        curriculum=lazy(self.curriculum, "Agent 3"), documents=lazy(self.documents, "Agent 4"),
                        marketing=lazy(self.marketing, "Agent 5"),
                        history=lambda: list(self.records), intake_curriculum=intake3, intake_document=intake4,
                        intake_marketing=intake5, marketing_options=lambda hist: course_options(lambda: hist),
                        marketing_pdf=lambda snap: str(self.pdf))
        self.service = OrchestratorService(agents, classify or make_classifier())

    def say(self, text, role="admin", sid="s1"):
        return self.service.handle(sid, role, text)


def approved_record(thread_id="c1", title="Medical Coding Fundamentals", status="approved") -> Agent3Record:
    return Agent3Record(thread_id=thread_id, title=title, status=status, saved_at="2026-11-02T10:00:00",
                        curriculum=curriculum(title), level="Beginner", industry="Healthcare", country="Egypt", framework="AHIMA")
