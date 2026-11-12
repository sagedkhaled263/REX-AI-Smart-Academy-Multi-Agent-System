"""The one object the UI talks to. It hides LangGraph: the page calls start / edit / regenerate / approve and
gets back a `Snapshot` it can render. Every call that changes something returns the new Snapshot.

The model and the course source are injected, so tests need neither network nor database."""
from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from . import config, courses
from .graph import APPROVED, AWAITING, DRAFTING, REJECTED, build_graph
from .schemas import Brief, Campaign, CourseFacts
from .writer import LLMCall


class CampaignError(ValueError):
    """The request cannot be done. The message is written for the user."""


@dataclass(frozen=True)
class Snapshot:
    thread_id: str
    status: str                       # drafting | awaiting_approval | approved | rejected
    campaign: Campaign | None = None
    note: str = ""                    # why the last action did not work (empty when it did)
    approved_at: str = ""
    reject_reason: str = ""
    problems: list[str] = field(default_factory=list)

    @property
    def can_approve(self) -> bool:
        return self.status == AWAITING and self.campaign is not None and self.campaign.approvable


class MarketingService:
    def __init__(self, llm: LLMCall, checkpointer: Any, *, course_lookup: Callable[[str], CourseFacts] | None = None,
                 max_attempts: int = config.MAX_ATTEMPTS, now: Callable[[], str] | None = None):
        self._lookup = course_lookup or courses.get_course
        self._progress: Callable[[str], None] | None = None
        self._conn: sqlite3.Connection | None = None
        self._saver = checkpointer
        extra = {"now": now} if now else {}
        self._graph = build_graph(llm, checkpointer, progress=lambda msg: self._progress and self._progress(msg),
                                  max_attempts=max_attempts, **extra)

    @classmethod
    def open(cls, llm: LLMCall, path: str | Path | None = None, **kwargs) -> "MarketingService":
        """A service whose checkpoints live in a SQLite file, so a pending approval survives a restart."""
        path = Path(path or config.CHECKPOINT_DB)         # read at call time, so it can be redirected
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)       # Streamlit calls us from several threads
        service = cls(llm, SqliteSaver(conn), **kwargs)
        service._conn = conn
        return service

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    # ---- reading -------------------------------------------------------------------------------------
    def snapshot(self, thread_id: str) -> Snapshot | None:
        state = self._graph.get_state({"configurable": {"thread_id": thread_id}})
        values = state.values
        if not values:
            return None
        waiting = tuple(state.next) == ("review",)
        campaign = Campaign.model_validate(values["campaign"]) if values.get("campaign") else None
        return Snapshot(thread_id=thread_id, status=AWAITING if waiting else values.get("status", DRAFTING),
                        campaign=campaign, note=values.get("note", ""), approved_at=values.get("approved_at", ""),
                        reject_reason=values.get("reject_reason", ""),
                        problems=campaign.problems() if campaign else [])
    def recent(self, limit: int = 10, scan: int = 500) -> list[Snapshot]:
        """The newest campaigns, so a pending approval can be reopened after a browser refresh or a restart.
        `scan` caps how many checkpoints are read: one campaign writes several."""
        ids: list[str] = []
        for i, saved in enumerate(self._saver.list(None)):
            tid = saved.config["configurable"]["thread_id"]
            if tid not in ids:
                ids.append(tid)
            if len(ids) >= limit or i + 1 >= scan:
                break
        return [snap for snap in (self.snapshot(t) for t in ids) if snap is not None]
    # ---- changing ------------------------------------------------------------------------------------
    def start(self, brief: Brief, *, thread_id: str | None = None,
              on_progress: Callable[[str], None] | None = None) -> Snapshot:
        """Write the first draft and stop at the approval gate."""
        course = self._lookup(brief.course_id)                        # raises CourseError before any model call
        thread_id = thread_id or f"a5-{uuid.uuid4().hex[:12]}"
        self._run({"brief": brief.model_dump(mode="json"), "course": course.model_dump(mode="json"),
                   "status": DRAFTING}, thread_id, on_progress)
        return self.snapshot(thread_id)

    def edit_part(self, thread_id: str, channel: str, variation: int, part: str, text: str) -> Snapshot:
        return self._decide(thread_id, {"action": "edit", "channel": channel, "variation": variation,
                                        "part": part, "text": text})

    def edit_strategy(self, thread_id: str, text: str) -> Snapshot:
        return self._decide(thread_id, {"action": "edit_strategy", "text": text})

    def regenerate(self, thread_id: str, target: str = "all",
                   on_progress: Callable[[str], None] | None = None) -> Snapshot:
        """target: 'all', 'strategy' or one channel key such as 'whatsapp'."""
        return self._decide(thread_id, {"action": "regenerate", "target": target}, on_progress)

    def approve(self, thread_id: str) -> Snapshot:
        return self._decide(thread_id, {"action": "approve"})

    def reject(self, thread_id: str, reason: str = "") -> Snapshot:
        return self._decide(thread_id, {"action": "reject", "reason": reason})

    # ---- internals -----------------------------------------------------------------------------------
    def _decide(self, thread_id: str, decision: dict, on_progress: Callable[[str], None] | None = None) -> Snapshot:
        current = self.snapshot(thread_id)
        if current is None:
            raise CampaignError("That campaign was not found.")
        if current.status != AWAITING:
            word = {APPROVED: "approved", REJECTED: "rejected"}.get(current.status, "not ready")
            raise CampaignError(f"This campaign is {word}, so it cannot be changed. Start a new one.")
        self._run(Command(resume=decision), thread_id, on_progress)
        return self.snapshot(thread_id)

    def _run(self, payload: Any, thread_id: str, on_progress: Callable[[str], None] | None) -> None:
        self._progress = on_progress
        try:
            self._graph.invoke(payload, {"configurable": {"thread_id": thread_id}})
        finally:
            self._progress = None
            


def build_default_service() -> MarketingService:
    """The real thing: Groq as the model, SQLite for checkpoints, Agent 3's approved courses as the source."""
    from .llm import make_llm
    return MarketingService.open(make_llm())