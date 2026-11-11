"""Per-conversation memory of the orchestrator (what is being asked, what waits for review)."""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field

from src.intake.engine import Intake, State

from .schemas import JobInfo, Plan


@dataclass
class Flow:
    """A list of questions being asked for one agent (the same scripted intake the Form/Chat mode uses)."""
    agent: str                  # curriculum | document | marketing
    intake: Intake
    state: State


@dataclass
class Session:
    id: str
    role: str = "admin"
    flow: Flow | None = None
    jobs: list[JobInfo] = field(default_factory=list)       # drafts waiting for the admin's decision
    offer: dict | None = None   # {"thread_id", "title"}: the curriculum just approved, offered to Agents 4 and 5
    queue: list[Plan] = field(default_factory=list)   # requests from the same message still to start, in order
    chat_thread: str = ""       # Agent 1's conversation id for this session
    recent: list = field(default_factory=list)   # last turns shown to the router model: ("admin" | "assistant", text)

    def __post_init__(self):
        self.chat_thread = self.chat_thread or f"orch-{self.id}"


class Sessions:
    """In-memory sessions. The agents keep the real work in their own checkpoint databases; this only remembers
    where the conversation is. One lock keeps two Streamlit threads from mixing a session up."""

    def __init__(self):
        self._items: dict[str, Session] = {}
        self._locks: dict[str, threading.RLock] = {}
        self.lock = threading.RLock()                     # guards the two dicts only, never held while an agent runs

    def lock_for(self, session_id: str) -> threading.RLock:
        """One lock per conversation: two messages of the SAME chat never run at once, but a long tender search
        in one admin session never makes a lead's chat wait."""
        with self.lock:
            return self._locks.setdefault(session_id, threading.RLock())

    def get(self, session_id: str | None, role: str = "admin") -> tuple[Session, bool]:
        """(session, created). A new id is made when none is given."""
        with self.lock:
            session_id = session_id or uuid.uuid4().hex[:12]
            created = session_id not in self._items
            if created:
                self._items[session_id] = Session(id=session_id, role=role)
            return self._items[session_id], created

    def drop(self, session_id: str) -> None:
        with self.lock:
            self._items.pop(session_id, None)
            self._locks.pop(session_id, None)
