"""The RFP research pipeline: search -> extract -> filter -> dedupe -> store -> notify.

The work is done by the LangGraph workflow in graph.py; run() keeps the interface the terminal command and the
Streamlit page use."""
from __future__ import annotations

import time  # noqa: F401  (tests patch pipeline.time.sleep; the graph uses the same time module)
from datetime import date
from typing import Callable

from . import notify as notify_mod, search as search_mod
from .extract import ExtractFn
from .graph import DailyLimitReached, build_graph, daily_limit_message  # noqa: F401  (re-exported)
from .schemas import RunReport, SearchPrefs
from .search import SearchFn
from .store import TenderStore


def run(search_fn: SearchFn, extract_fn: ExtractFn, store: TenderStore,
        send_email: notify_mod.SendFn | None = None, today: date | None = None,
        queries: list[tuple[str, str]] | None = None,
        progress: Callable[[int, int], None] | None = None, rescan: bool = False,
        prefs: SearchPrefs | None = None) -> RunReport:
    graph = build_graph(search_fn, extract_fn, store, send_email, today or date.today(), progress)
    state = graph.invoke({"prefs": prefs or SearchPrefs(), "queries": queries, "rescan": rescan})
    return state["report"]


def build_default():
    """Real search + real model + the default database. Needs TAVILY_API_KEY and GROQ_API_KEY."""
    from .extract import make_extractor, make_llm
    return search_mod.make_tavily_search(), make_extractor(make_llm()), TenderStore()
