"""What the orchestrator does for each kind of message. Every method returns a `Reply`.

Rules it keeps (from the project brief):
  - Nothing is approved, published or sent unless the admin says so; "approve" always goes to the agent's own review.
  - The agents' own checks stay in charge: if an agent refuses to approve a draft, the admin is told why.
  - Information already known (the curriculum just approved, a course title in the message) is used, not asked again.
"""
from __future__ import annotations

from pydantic import ValidationError

from src.intake.engine import State

from . import config
from .agents import AgentUnavailable, Agents
from .drivers import Outcome
from .router import Context
from .schemas import JobInfo, Plan, Reply
from .session import Flow, Session

ABORT = {"exit", "quit", "stop", "never mind", "nevermind", "forget it", "/cancel", "الغاء", "إلغاء"}
AGENT_LABEL = {"curriculum": "curriculum", "document": "document", "marketing": "campaign"}

HELP = ("I can route your request to the right agent:\n"
        "- **Courses**: ask about courses, prices or a recommendation (Agent 1)\n"
        "- **Tenders**: \"find training tenders in Egypt\" (Agent 2)\n"
        "- **Curriculum**: \"create a curriculum for Medical Coding\" (Agent 3)\n"
        "- **Documents**: \"write a participant guide\" (Agent 4), from an approved curriculum\n"
        "- **Campaigns**: \"create a LinkedIn campaign\" (Agent 5), from an approved curriculum\n"
        "- **Status**: \"what's waiting for me?\"\n\n"
        "Drafts always wait for your approval. Nothing is sent or published automatically.")


class Actions:
    def __init__(self, agents: Agents, drivers: dict):
        self.agents, self.drivers = agents, drivers

    # ------------------------------------------------------------------ helpers
    def reply(self, session: Session, text: str, agent: str | None = None, artifacts=None) -> Reply:
        return Reply(text=text, session_id=session.id, agent=agent, waiting=list(session.jobs),
                     artifacts=list(artifacts or []), in_flow=session.flow is not None)

    def _try(self, label: str, fn):
        """(value, None) or (None, message for the admin). One failing agent never crashes the conversation."""
        try:
            return fn(), None
        except AgentUnavailable as exc:
            return None, f"{exc}. The other agents still work."
        except ValidationError as exc:
            return None, f"{label} rejected the request: {exc.errors()[0].get('msg', 'invalid input')}."
        except ValueError as exc:
            if type(exc).__module__.startswith("src."):            # an agent's own message, written for the user
                return None, str(exc)
            return None, f"Something went wrong with {label}: {str(exc)[:200]}. Nothing was approved or sent."
        except Exception as exc:
            return None, f"Something went wrong with {label}: {type(exc).__name__}: {str(exc)[:200]}. Nothing was approved or sent."

    def rehydrate(self, session: Session) -> None:
        """After a restart the agents still hold their drafts; list the ones waiting for the admin again."""
        found: list[JobInfo] = []
        try:
            for r in self.agents.history():
                if r.status == "in_review":
                    found.append(JobInfo(agent="curriculum", thread_id=r.thread_id, title=r.title))
        except Exception:
            pass
        try:
            for snap in self.agents.marketing.get().recent():
                if snap.status == "awaiting_approval" and snap.campaign:
                    found.append(JobInfo(agent="marketing", thread_id=snap.thread_id, title=snap.campaign.course.title))
        except Exception:
            pass
        known = {j.thread_id for j in session.jobs}
        session.jobs += [j for j in found if j.thread_id not in known]

    # ------------------------------------------------------------------ Agent 1
    def chat(self, session: Session, message: str) -> Reply:
        r, err = self._try("the REX Assistant", lambda: self.agents.chat.get().chat(session.chat_thread, message))
        return self.reply(session, err or r.reply, agent="course_chat")

    # ------------------------------------------------------------------ Agent 2
    def tenders(self, session: Session, plan: Plan) -> Reply:
        from src.agent2.schemas import SearchPrefs, Status

        prefs = SearchPrefs(countries=plan.countries, categories=plan.categories, focus=plan.focus)
        report, err = self._try("Tender Research", lambda: self.agents.tenders.get().search(prefs))
        if err:
            return self.reply(session, err, agent="tender_search")
        lines = [f"Searched for: {report.scope}.",
                 f"{len(report.new)} new tender(s) from {report.analyzed} pages read ({report.searched} found)."]
        for t in report.new[:config.MAX_TENDERS_LISTED]:
            action = "flagged for review" if t.status == Status.FLAGGED else "added to the monitored pipeline"
            lines.append(f"- **{t.country}** | deadline {t.deadline or 'not stated'} | {t.title} ({t.organization}), {action}\n  {t.submission_url}")
        if len(report.new) > config.MAX_TENDERS_LISTED:
            lines.append(f"... and {len(report.new) - config.MAX_TENDERS_LISTED} more in the Tender Research dashboard.")
        if report.seen_before:
            lines.append(f"{report.seen_before} page(s) were skipped because they were already read recently.")
        if report.stopped:
            lines.append(f"The search stopped early: {report.stopped}.")
        if report.errors:
            lines.append(f"{len(report.errors)} warning(s) during the search (see the dashboard).")
        return self.reply(session, "\n\n".join(lines), agent="tender_search")

    # ------------------------------------------------------------------ question flows (Agents 3, 4, 5)
    def _prefill(self, intake, state: State, hints: dict) -> None:
        """Use what is already known. Every value goes through the question's own parser, so a bad hint is ignored."""
        for q in intake.questions:
            raw = hints.get(q.key)
            if raw and q.kind == "single" and q.key not in state.answers and q.when(state.answers):
                try:
                    state.answers[q.key] = q.parse(raw)
                except ValueError:
                    pass

    def start_flow(self, session: Session, plan: Plan) -> Reply:
        driver = self.drivers[plan.intent]
        offer, notes = session.offer, []
        hints = {k: v for k, v in driver.hints(plan).items() if v}

        def prepare():
            if plan.intent == "curriculum":
                return driver.new_intake(), {}
            records = self.agents.history()
            if plan.intent == "document":
                intake = driver.new_intake(records)
                if offer and any(r.thread_id == offer["thread_id"] for r in records):
                    return intake, {"course_source": "agent3", "course_pick": offer["thread_id"]}
                return intake, {}
            options = self.agents.marketing_options(records)
            if not options:
                return None, {}
            intake = driver.new_intake(options)
            return intake, ({"course": offer["thread_id"]} if offer and offer["thread_id"] in dict(options) else {})

        prepared, err = self._try(driver.name, prepare)
        if err:
            return self.reply(session, err, agent=plan.intent)
        intake, known = prepared
        if intake is None:
            return self.reply(session, "There is no approved curriculum yet, and a campaign is always built from one. "
                              "Say **create a curriculum for ...** first.", agent=plan.intent)
        state = State(answers=dict(known))
        if known and offer:
            notes.append(f"Using the curriculum you just approved: **{offer['title']}**.")
        self._prefill(intake, state, hints)
        first = [intake.intro] if intake.intro else []
        notes.append("_Type **exit** at any time to stop this request._")
        session.flow = Flow(plan.intent, intake, state)
        return self.reply(session, "\n\n".join(first + notes + intake._ask(state)), agent=plan.intent)

    def continue_flow(self, session: Session, message: str) -> Reply:
        flow, said = session.flow, message.strip().casefold()
        if said in ABORT or (said == "cancel" and not flow.state.undo):
            session.flow = None
            return self.reply(session, "Okay, I stopped that request. Nothing was started.", agent=flow.agent)
        messages = flow.intake.reply(flow.state, message)
        if flow.state.phase != "done":
            return self.reply(session, "\n\n".join(messages), agent=flow.agent)
        session.flow, result = None, flow.state.result
        driver = self.drivers[flow.agent]
        outcome, err = self._try(driver.name, lambda: driver.start(result))
        if err:
            return self.reply(session, "\n\n".join(messages + [err]), agent=flow.agent)
        return self._finish(session, outcome, flow.agent, prefix=messages)

    # ------------------------------------------------------------------ review (approve / changes)
    def _pick(self, session: Session, plan: Plan):
        jobs = [j for j in session.jobs if plan.target in (None, j.agent)]
        if len(jobs) == 1:
            return jobs[0], None
        if not jobs:
            return None, f"No {AGENT_LABEL.get(plan.target, 'draft')} is waiting for your decision."
        listing = "\n".join(f"{i}. {AGENT_LABEL[j.agent]}: {j.title}" for i, j in enumerate(jobs, 1))
        return None, ("More than one draft is waiting:\n" + listing +
                      "\n\nSay which one, for example **approve the campaign** or **change the curriculum**.")

    def review(self, session: Session, plan: Plan, message: str, approve: bool) -> Reply:
        job, ask = self._pick(session, plan)
        if job is None:
            return self.reply(session, ask)
        driver = self.drivers[job.agent]
        outcome, err = self._try(driver.name, lambda: driver.approve(job) if approve else driver.changes(job, message))
        if err:
            return self.reply(session, err, agent=job.agent)
        return self._finish(session, outcome, job.agent, job=job)

    def _finish(self, session: Session, outcome: Outcome, agent: str, job: JobInfo | None = None, prefix=()) -> Reply:
        """Update what is waiting, remember an approved curriculum, and word the reply."""
        done_id = job.thread_id if job else None
        if outcome.job:
            done_id = outcome.job.thread_id
            session.jobs = [j for j in session.jobs if j.thread_id != done_id] + [outcome.job]
        elif done_id:
            session.jobs = [j for j in session.jobs if j.thread_id != done_id]
        text = "\n\n".join(list(prefix) + [outcome.text])
        if agent == "curriculum" and outcome.status == "approved" and job:
            session.offer = {"thread_id": job.thread_id, "title": job.title}
            text += ("\n\nNext, I can write a **marketing campaign** (Agent 5) or a **document** such as a participant "
                     "guide (Agent 4) for it. Just ask, and I will start with this course.")
        return self.reply(session, text, agent=agent, artifacts=outcome.artifacts)

    # ------------------------------------------------------------------ status, help, unclear
    def status(self, session: Session) -> Reply:
        lines = []
        if session.jobs:
            lines.append("**Waiting for your decision:**\n" + "\n".join(
                f"{i}. {AGENT_LABEL[j.agent]}: {j.title}" for i, j in enumerate(session.jobs, 1)))
        else:
            lines.append("Nothing is waiting for your decision.")
        if session.flow:
            lines.append(f"I am also in the middle of a {AGENT_LABEL[session.flow.agent]} request (type **exit** to stop it).")
        if session.offer:
            lines.append(f"Approved curriculum ready for a campaign or a document: **{session.offer['title']}**.")
        return self.reply(session, "\n\n".join(lines), agent="status")

    def meta(self, session: Session, intent: str) -> Reply:
        if intent == "help":
            return self.reply(session, HELP, agent="help")
        if intent == "cancel":
            return self.reply(session, "There is nothing to cancel right now.", agent="help")
        return self.reply(session, "I am not sure what you would like to do.\n\n" + HELP, agent="help")
