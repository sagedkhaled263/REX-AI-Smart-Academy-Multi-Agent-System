"""One driver per agent that waits for human review (Agents 3, 4 and 5).

A driver knows how to start its agent from a finished intake, how to approve a draft, how to ask for changes,
and how to describe each result in a chat message. The decisions themselves stay with the agent: the driver never
approves anything on its own, and it shows the agent's own refusal when a draft cannot be approved yet.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .agents import Agents
from .schemas import Artifact, JobInfo, Plan


@dataclass
class Outcome:
    text: str
    status: str                       # in_review (a draft waits for a decision) | approved | rejected | failed
    job: JobInfo | None = None        # the draft that is now waiting
    artifacts: list[Artifact] = field(default_factory=list)


def _bullets(items: list[str], limit: int = 12) -> str:
    shown = [f"{i}. {x}" for i, x in enumerate(items[:limit], 1)]
    if len(items) > limit:
        shown.append(f"... and {len(items) - limit} more")
    return "\n".join(shown)


def _pdf(label: str, path: str | None) -> list[Artifact]:
    return [Artifact(label=label, path=path)] if path and Path(path).exists() else []


class CurriculumDriver:
    agent = "curriculum"
    name = "Curriculum Research (Agent 3)"

    def __init__(self, agents: Agents):
        self.a = agents

    def new_intake(self):
        return self.a.intake_curriculum()

    def hints(self, plan: Plan) -> dict:
        return {"course_title": plan.course_title, "target_audience": plan.audience}

    def start(self, request) -> Outcome:
        return self._outcome(self.a.curriculum.get().start(request))

    def approve(self, job: JobInfo) -> Outcome:
        return self._outcome(self.a.curriculum.get().review(job.thread_id, approve=True))

    def changes(self, job: JobInfo, feedback: str) -> Outcome:
        return self._outcome(self.a.curriculum.get().review(job.thread_id, approve=False, feedback=feedback))

    def _outcome(self, resp) -> Outcome:
        title = resp.curriculum.title if resp.curriculum else "the curriculum"
        if resp.status == "failed":
            return Outcome(f"The curriculum could not be created: {'; '.join(resp.errors) or 'unknown problem'}.", "failed")
        if resp.status == "approved":
            return Outcome(f"**Curriculum approved: {title}.**", "approved", artifacts=_pdf("Approved curriculum (PDF)", resp.pdf_path))
        cur, hours = resp.curriculum, sum(m.hours for m in resp.curriculum.modules)
        lines = [f"**Draft curriculum ready: {title}**",
                 f"{len(cur.modules)} modules, {hours} hours in total, based on {len(resp.sources)} web source{'s' if len(resp.sources) != 1 else ''}.",
                 _bullets([f"{m.title} ({m.hours} h)" for m in cur.modules])]
        if resp.alignment:
            missing = [i.requirement for i in resp.alignment.missing][:3]
            lines.append(f"Proposed alignment with {resp.alignment.framework}: {resp.alignment.coverage_percent:g}% covered"
                         + (f"; not covered: {'; '.join(missing)}" if missing else "")
                         + ". (This is a proposal, not an accreditation.)")
        lines.append("Reply **approve** to approve it, or tell me what to change.")
        job = JobInfo(agent="curriculum", thread_id=resp.thread_id, title=title)
        return Outcome("\n\n".join(lines), "in_review", job)


class DocumentDriver:
    agent = "document"
    name = "Educational Content (Agent 4)"

    def __init__(self, agents: Agents):
        self.a = agents

    def new_intake(self, records: list):
        return self.a.intake_document(records)

    def hints(self, plan: Plan) -> dict:
        return {"doc_type": plan.doc_type, "audience": plan.audience, "language": plan.language}

    def start(self, result) -> Outcome:
        course, request = result
        return self._outcome(self.a.documents.get().start(course, request))

    def approve(self, job: JobInfo) -> Outcome:
        svc = self.a.documents.get()
        return self._outcome(svc.review(job.thread_id, svc.get(job.thread_id).document, approve=True), job)

    def changes(self, job: JobInfo, feedback: str) -> Outcome:
        svc = self.a.documents.get()
        return self._outcome(svc.review(job.thread_id, svc.get(job.thread_id).document, approve=False, feedback=feedback), job)

    def _outcome(self, resp, job: JobInfo | None = None) -> Outcome:
        if resp.status == "failed":
            return Outcome(f"The document could not be created: {'; '.join(resp.errors) or 'unknown problem'}.", "failed")
        doc = resp.document
        if resp.status == "approved":
            return Outcome(f"**Document approved: {doc.title}.**", "approved", artifacts=_pdf("Approved document (PDF)", resp.pdf_path))
        job = job or JobInfo(agent="document", thread_id=resp.thread_id, title=doc.title)
        lines = [f"**Draft document ready: {doc.title}**", _bullets([s.heading for s in doc.sections])]
        problems = [f"{s.heading}: {w}" for s in doc.sections for w in s.warnings] or resp.errors
        if problems:
            lines.append("It cannot be approved yet:\n" + "\n".join(f"- {p}" for p in problems[:5]))
        lines.append("Reply **approve** to approve it, or tell me what to change.")
        return Outcome("\n\n".join(lines), "in_review", job)


class MarketingDriver:
    agent = "marketing"
    name = "AI Marketing (Agent 5)"

    def __init__(self, agents: Agents):
        self.a = agents

    def new_intake(self, options: list):
        return self.a.intake_marketing(options)

    def hints(self, plan: Plan) -> dict:
        return {"audience": plan.audience, "language": plan.language, "channels": ", ".join(plan.platforms)}

    def start(self, brief) -> Outcome:
        return self._settled(self.a.marketing.get().start(brief))

    def _settled(self, snap, job: JobInfo | None = None, prefix: str = "") -> Outcome:
        """The campaign agent's checks can refuse a draft (a forbidden word the model slipped in). Ask for a fresh draft
        a couple of times before bothering the admin. The checks themselves stay in charge: a draft that still fails
        is shown with its problems and can never be approved."""
        svc, tries = self.a.marketing.get(), 0
        while (snap.status == "awaiting_approval" and snap.campaign is not None and snap.problems
               and tries < config.MAX_AUTO_REDRAFTS):
            snap, tries = svc.regenerate(snap.thread_id, "all"), tries + 1
        if tries:
            note = (f"Agent 5's checks refused the first draft, so I wrote a fresh one"
                    f"{f' ({tries} times)' if tries > 1 else ''}. ")
            prefix = prefix + note
        return self._outcome(snap, job, prefix=prefix)

    def approve(self, job: JobInfo) -> Outcome:
        snap = self.a.marketing.get().approve(job.thread_id)
        if snap.status != "approved":
            return self._outcome(snap, job, prefix="I cannot approve it yet. ")
        try:
            artifacts = _pdf("Approved campaign (PDF)", self.a.marketing_pdf(snap))
        except Exception:               # the PDF is a convenience; the approval itself already happened
            artifacts = []
        return Outcome(f"**Campaign approved: {snap.campaign.course.title}.** Copy each message and publish it yourself: "
                       "nothing is sent or posted automatically.", "approved", artifacts=artifacts)

    def changes(self, job: JobInfo, feedback: str) -> Outcome:
        svc = self.a.marketing.get()
        if re.search(r"\b(reject|discard|drop it)\b", feedback, re.I):
            svc.reject(job.thread_id, feedback)
            return Outcome("Campaign rejected. Nothing was kept or sent.", "rejected")
        # the campaign writer takes no free-text feedback: "changes" means writing a fresh draft
        return self._settled(svc.regenerate(job.thread_id, "all"), job,
                             prefix="I wrote a fresh draft of the whole campaign. (To edit single messages, use the AI Marketing page.) ")

    def _outcome(self, snap, job: JobInfo | None = None, prefix: str = "") -> Outcome:
        if snap.status == "rejected":
            return Outcome("The campaign was rejected.", "rejected")
        if snap.campaign is None:
            return Outcome(f"The campaign could not be written. {snap.note}".strip(), "failed")
        c = snap.campaign
        job = job or JobInfo(agent="marketing", thread_id=snap.thread_id, title=c.course.title)
        channels = [f"{x.channel}: {len(x.variations)} variation(s)" for x in c.channels if x.variations]
        lines = [f"{prefix}**Campaign draft ready for: {c.course.title}**", _bullets(channels)]
        if snap.problems:
            lines.append("It cannot be approved yet:\n" + "\n".join(f"- {p}" for p in snap.problems[:5]))
        lines.append("Reply **approve** to approve it, or **changes** for a fresh draft (or **reject**).")
        return Outcome("\n\n".join(lines), "in_review", job)


def build_drivers(agents: Agents) -> dict:
    return {d.agent: d for d in (CurriculumDriver(agents), DocumentDriver(agents), MarketingDriver(agents))}
