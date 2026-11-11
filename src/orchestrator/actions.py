"""What the orchestrator does for each kind of message. Every method returns a `Reply`.

Rules it keeps (from the project brief):
  - Nothing is approved, published or sent unless the admin says so; "approve" always goes to the agent's own review.
  - The agents' own checks stay in charge: if an agent refuses to approve a draft, the admin is told why.
  - Information already known (the curriculum just approved, a course title in the message) is used, not asked again.
"""
from __future__ import annotations

import re

from pydantic import ValidationError

from src.intake.engine import _YES, State

from . import config
from .agents import AgentUnavailable, Agents
from .drivers import Outcome
from .router import Context, match_options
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
        "- **Several at once**: \"a curriculum for Data Engineering, a campaign and a document for it\" runs them in order\n"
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

        if plan.unknown_countries:
            return self.reply(session, f"I can search tenders in **Egypt** and **Saudi Arabia**, but I do not recognise "
                              f"\"{', '.join(plan.unknown_countries)}\". Which country do you mean? (Nothing was searched.)",
                              agent="tender_search")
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
    def _prefill(self, intake, state: State, hints: dict) -> list[str]:
        """Use everything the message already says, so it is never asked again. Each value goes through the question's own
        parser (a number, an option name, a word of an option's label), so a wrong or invented value is ignored and the
        question is simply asked. Returns the labels that were filled. The final summary shows them all for a check."""
        filled = []
        for q in intake.questions:
            raw = hints.get(q.key)
            if not raw or q.key in state.answers or not q.when(state.answers):
                continue
            try:
                if q.kind == "list":
                    items = [q.parse(x.strip()) for x in re.split(r"[;\n]", raw) if x.strip()]
                    if len(items) < q.min_items:
                        continue
                    value = items
                else:
                    value = self._parse_hint(q, raw)
            except ValueError:
                continue
            state.answers[q.key] = value
            filled.append(q.label)
        return filled

    @staticmethod
    def _parse_hint(q, raw: str):
        try:
            return q.parse(raw)
        except ValueError:
            if q.options:                                   # "linkedin", "beginner": a unique word of an option's label
                hits = match_options(raw, [label for _, label in q.options])
                if len(hits) == 1:
                    return q.parse(str(hits[0] + 1))
            raise

    def start_flow(self, session: Session, plan: Plan) -> Reply:
        """Start the first request; the rest of a multi-request message waits in session.queue and starts one by one
        after each approval (nothing is ever approved on the admin's behalf)."""
        if plan.tasks:
            session.queue = [plan.model_copy(update={"intent": t, "tasks": []}) for t in plan.tasks[1:]]
            plan = plan.model_copy(update={"intent": plan.tasks[0], "tasks": []})
            names = [AGENT_LABEL[t] for t in [plan.intent] + [q.intent for q in session.queue]]
            note = "I understood **" + " -> ".join(names) + "**. I will take them one at a time; each draft waits for your approval."
            reply = self._start_one(session, plan)
            if session.flow is None and not session.jobs:
                session.queue = []                      # the first one could not start, so the others are cancelled
            reply.text = note + "\n\n" + reply.text
            return reply
        return self._start_one(session, plan)

    @staticmethod
    def _narrow(items: list, hint: str, label, notes: list):
        """Use the course the admin named. (items still to choose from, the one course if the name is clear)."""
        if not hint or len(items) < 1:
            return items, None
        hits = match_options(hint, [label(x) for x in items])
        if len(hits) == 1:
            notes.append(f"Using the course you named: **{label(items[hits[0]]).split(' | ')[0]}**.")
            return items, items[hits[0]]
        if len(hits) > 1:
            notes.append(f"I found {len(hits)} courses matching \"{hint}\". Which one?")
            return [items[i] for i in hits], None
        core = re.sub(r"\(.*?\)", " ", hint).strip()               # "Data Engineering (ITIDA Accredited Track 03)"
        close = match_options(core, [label(x) for x in items]) if core and core != hint else []
        if close:                                                    # similar, not the same: the admin decides
            notes.append(f"There is no approved curriculum named exactly \"{hint}\". The closest approved course"
                         f"{'s are' if len(close) > 1 else ' is'} below. Pick one, or type **exit** and say "
                         f"**create a curriculum for {hint}** to make and approve it first.")
            return [items[i] for i in close], None
        notes.append(f"I could not find an approved curriculum for \"{hint}\". Campaigns and documents are built only from "
                     f"approved curricula, not from the course catalog. Pick one below, or type **exit** and say "
                     f"**create a curriculum for {hint}** first.")
        return items, None

    def _start_one(self, session: Session, plan: Plan) -> Reply:
        driver = self.drivers[plan.intent]
        offer, notes = session.offer, []
        hints = {k: v for k, v in driver.hints(plan).items() if v}
        hints.update({d.key: d.value for d in plan.details})        # what the message states beyond the main fields

        def prepare():
            if plan.intent == "curriculum":
                return driver.new_intake(), {}
            records = self.agents.history()
            hint = plan.course_title
            if plan.intent == "document":
                pool, named = self._narrow(records, hint, lambda r: r.curriculum.title, notes)
                intake = driver.new_intake(pool)
                if named:
                    return intake, {"course_source": "agent3", "course_pick": named.thread_id}
                if len(pool) == 1 and not offer:
                    notes.append(f"There is only one approved curriculum, **{pool[0].curriculum.title}**, so I am using it.")
                    return intake, {"course_source": "agent3", "course_pick": pool[0].thread_id}
                if offer and any(r.thread_id == offer["thread_id"] for r in pool):
                    return intake, {"course_source": "agent3", "course_pick": offer["thread_id"]}
                return intake, {}
            options = self.agents.marketing_options(records)
            if not options:
                return None, {}
            pool, named = self._narrow(options, hint, lambda o: o[1], notes)
            intake = driver.new_intake(pool)
            if named:
                return intake, {"course": named[0]}
            if len(pool) == 1:                                          # nothing to choose between
                notes.append(f"There is only one approved course, **{pool[0][1].split(' | ')[0]}**, so I am using it.")
                return intake, {"course": pool[0][0]}
            return intake, ({"course": offer["thread_id"]} if offer and offer["thread_id"] in dict(pool) else {})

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
        filled = [x for x in self._prefill(intake, state, hints) if x != "Course"]
        if filled:
            notes.append("From your message I already have: **" + "**, **".join(filled) + "**. I will not ask those again.")
        first = [intake.intro] if intake.intro else []
        notes.append("_Type **exit** at any time to stop this request._")
        session.flow = Flow(plan.intent, intake, state)
        return self.reply(session, "\n\n".join(first + notes + intake._ask(state)), agent=plan.intent)

    # ---- a request is in progress: is this message its answer?
    def current_question(self, session: Session) -> str:
        flow = session.flow
        q = flow.intake.current(flow.state)
        return flow.intake.format_question(q) if q else "Reply yes to start, change N to edit an answer, or restart."

    def is_answer(self, session: Session, message: str) -> bool:
        """True when the message is certainly an answer (so no model call is needed): a command, a number or option of a
        choice question, or a reply to the final summary. Free-text answers are left to the router, which sees the question."""
        flow, said = session.flow, message.strip().casefold()
        if said in ABORT | {"skip", "back", "restart", "start over", "help", "?", "done", "cancel"}:
            return True
        if flow.state.phase == "confirm":
            return said in _YES or bool(re.fullmatch(r"(?:change|edit)\s+\d+", said))
        q = flow.intake.current(flow.state)
        if q is not None and q.options and q.kind == "single":
            try:
                q.parse(message.strip())
                return True
            except ValueError:
                return bool(self._option_matches(q, message))
        return False

    @staticmethod
    def _option_matches(q, message: str) -> list[int]:
        return match_options(message, [label for _, label in q.options])

    def remind(self, session: Session, reply: Reply) -> Reply:
        """After a side question, show the question that is still open."""
        flow = session.flow
        reply.text += f"\n\n---\n_Back to your {AGENT_LABEL[flow.agent]} request (type **exit** to stop it):_\n\n" + self.current_question(session)
        reply.in_flow = True
        return reply

    def continue_flow(self, session: Session, message: str) -> Reply:
        flow, said = session.flow, message.strip().casefold()
        if said in ABORT or (said == "cancel" and not flow.state.undo):
            session.flow, session.queue = None, []
            return self.reply(session, "Okay, I stopped that request. Nothing was started.", agent=flow.agent)
        q = flow.intake.current(flow.state)
        if flow.state.phase == "asking" and q is not None and q.options and q.kind == "single":
            try:
                q.parse(message.strip())
            except ValueError:
                hits = self._option_matches(q, message)          # "data mining course" instead of a number
                if len(hits) == 1:
                    message = str(hits[0] + 1)
                elif len(hits) > 1:
                    listing = "\n".join(f"{i + 1}. {q.options[i][1]}" for i in hits)
                    return self.reply(session, f"That matches {len(hits)} options:\n\n{listing}\n\nWhich one? Send its number.", agent=flow.agent)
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
        if outcome.status in ("failed", "rejected"):
            session.queue = []
        elif outcome.status == "approved" and session.queue and session.flow is None:
            return self._next_in_queue(session, outcome, agent, job, text)
        if agent == "curriculum" and outcome.status == "approved" and job:
            session.offer = {"thread_id": job.thread_id, "title": job.title}
            text += ("\n\nNext, I can write a **marketing campaign** (Agent 5) or a **document** such as a participant "
                     "guide (Agent 4) for it. Just ask, and I will start with this course.")
        return self.reply(session, text, agent=agent, artifacts=outcome.artifacts)

    def _next_in_queue(self, session: Session, outcome: Outcome, agent: str, job: JobInfo | None, text: str) -> Reply:
        if agent == "curriculum" and job:
            session.offer = {"thread_id": job.thread_id, "title": job.title}
        nxt = session.queue.pop(0)
        started = self._start_one(session, nxt)
        if session.flow is None and not session.jobs:
            session.queue = []
        more = f" Still to come after this: {', '.join(AGENT_LABEL[q.intent] for q in session.queue)}." if session.queue else ""
        started.text = f"{text}\n\nNext in your request: **{AGENT_LABEL[nxt.intent]}**.{more}\n\n{started.text}"
        started.artifacts = list(outcome.artifacts) + list(started.artifacts)
        return started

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

    def usable_courses(self, session: Session) -> Reply:
        """Campaigns and documents are built only from curricula approved in Agent 3, so list exactly those."""
        options, err = self._try("the curriculum history", lambda: self.agents.marketing_options(self.agents.history()))
        if err:
            return self.reply(session, err, agent="usable_courses")
        if not options:
            text = ("No curriculum is approved yet, and campaigns and documents are always built from an approved curriculum "
                    "(not from the course catalog). Say **create a curriculum for ...** to start one.")
        else:
            listing = "\n".join(f"{i}. {label}" for i, (_, label) in enumerate(options, 1))
            text = ("Campaigns and documents are built from curricula approved in Agent 3. These are ready:\n\n" + listing +
                    "\n\nSay **create a LinkedIn campaign** or **write a participant guide** and I will ask which one.")
        return self.reply(session, text, agent="usable_courses")

    def meta(self, session: Session, intent: str) -> Reply:
        if intent == "help":
            return self.reply(session, HELP, agent="help")
        if intent == "cancel":
            if session.flow is not None:
                agent = session.flow.agent
                session.flow, session.queue = None, []
                return self.reply(session, "Okay, I stopped that request. Nothing was started.", agent=agent)
            if session.queue:
                session.queue = []
                return self.reply(session, "Okay, I dropped the rest of that request.", agent="help")
            return self.reply(session, "There is nothing to cancel right now.", agent="help")
        return self.reply(session, "I am not sure what you would like to do.\n\n" + HELP, agent="help")
