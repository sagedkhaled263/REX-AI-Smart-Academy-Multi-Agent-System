"""Public interface of Agent 2: what the UI and the orchestrator call (same shape as Agents 3 and 4).

    service = build_default_service()                 # needs TAVILY_API_KEY and GROQ_API_KEY
    report = service.search(SearchPrefs(countries=["Egypt"]))
"""
from __future__ import annotations

from typing import Callable

from . import notify as notify_mod, pipeline
from .extract import ExtractFn
from .schemas import RunReport, SearchPrefs
from .search import SearchFn
from .store import TenderStore


class Agent2Service:
    def __init__(self, search_fn: SearchFn, extract_fn: ExtractFn, store: TenderStore,
                 send_email: notify_mod.SendFn | None = None):
        self.search_fn, self.extract_fn, self.store, self.send_email = search_fn, extract_fn, store, send_email

    def search(self, prefs: SearchPrefs | None = None, rescan: bool = False,
               progress: Callable[[int, int], None] | None = None) -> RunReport:
        """One research run (the LangGraph workflow in graph.py). New tenders are stored and alerted."""
        return pipeline.run(self.search_fn, self.extract_fn, self.store, send_email=self.send_email,
                            progress=progress, rescan=rescan, prefs=prefs)


def build_default_service() -> Agent2Service:
    """Wires the real dependencies. Raises RuntimeError when an API key is missing."""
    return Agent2Service(*pipeline.build_default())


def run(prefs: SearchPrefs | None = None, rescan: bool = False) -> RunReport:
    """Orchestrator contract: one research run, the report out."""
    return build_default_service().search(prefs, rescan)
