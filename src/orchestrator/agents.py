"""The five agents as the orchestrator sees them.

Every agent is built lazily, the first time it is needed, because each one needs its own keys (Groq, Tavily).
A missing key then only disables THAT agent, with a clear message; the rest of the system keeps working.
Tests pass in fakes instead of the real services.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


class AgentUnavailable(RuntimeError):
    """An agent cannot be used right now (missing key, missing data). The message is written for the admin."""


class Lazy:
    def __init__(self, factory: Callable[[], Any], name: str):
        self._factory, self.name, self._value = factory, name, None

    @classmethod
    def of(cls, value: Any, name: str = "agent") -> "Lazy":
        lazy = cls(lambda: value, name)
        lazy._value = value
        return lazy

    def get(self) -> Any:
        if self._value is None:
            try:
                self._value = self._factory()
            except AgentUnavailable:
                raise
            except Exception as exc:                  # a missing API key shows up here
                raise AgentUnavailable(f"{self.name} is not available: {exc}") from exc
        return self._value


# ---- the default wiring (real services). Imports are lazy so importing the orchestrator stays cheap.
def _chat():
    from src.agent1.service import build_default_service
    return build_default_service()


def _tenders():
    from src.agent2.service import build_default_service
    return build_default_service()


def _curriculum():
    from src.agent3.service import build_default_service
    return build_default_service()


def _documents():
    from src.agent4.service import build_default_service
    return build_default_service()


def _marketing():
    from src.agent5.service import build_default_service
    return build_default_service()


def _history():
    from src.agent4.history import list_agent3_history
    return list_agent3_history()


def _intake_curriculum():
    from src.agent3.intake import build_intake
    return build_intake()


def _intake_document(records):
    from src.agent4.intake import build_intake
    return build_intake(records)


def _intake_marketing(options):
    from src.agent5.intake import build_intake
    return build_intake(options)


def _marketing_options(history):
    from src.agent5.courses import course_options
    return course_options(lambda: history)


def _marketing_pdf(snapshot) -> str | None:
    from src.agent5 import config, pdf_export
    return pdf_export.export_pdf(snapshot.campaign, approved=True, out_dir=config.OUTPUT_DIR / snapshot.thread_id,
                                 approved_at=snapshot.approved_at)


@dataclass
class Agents:
    chat: Lazy                 # Agent 1: chat(thread_id, message) -> .reply
    tenders: Lazy              # Agent 2: search(prefs) -> RunReport
    curriculum: Lazy           # Agent 3: start(request), review(thread_id, approve, feedback)
    documents: Lazy            # Agent 4: start(course, request), get(thread_id), review(...)
    marketing: Lazy            # Agent 5: start(brief), approve(thread_id), regenerate(...), reject(...), recent()
    history: Callable[[], list] = _history                           # Agent 3's saved curricula, newest first
    intake_curriculum: Callable[[], Any] = _intake_curriculum
    intake_document: Callable[[list], Any] = _intake_document
    intake_marketing: Callable[[list], Any] = _intake_marketing
    marketing_options: Callable[[list], list] = _marketing_options   # (course_id, label) of approved curricula
    marketing_pdf: Callable[[Any], str | None] = _marketing_pdf


def build_default_agents() -> Agents:
    return Agents(chat=Lazy(_chat, "REX Assistant (Agent 1)"), tenders=Lazy(_tenders, "Tender Research (Agent 2)"),
                  curriculum=Lazy(_curriculum, "Curriculum Research (Agent 3)"),
                  documents=Lazy(_documents, "Educational Content (Agent 4)"),
                  marketing=Lazy(_marketing, "AI Marketing (Agent 5)"))
