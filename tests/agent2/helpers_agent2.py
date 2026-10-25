"""Shared test data for Agent 2."""
from datetime import date

from src.agent2.schemas import RawExtraction
from src.agent2.store import TenderStore
from src.agent2 import pipeline

TODAY = date(2026, 10, 23)


def raw(**kw) -> RawExtraction:
    data = dict(is_tender=True, is_relevant=True, title="IT Training Services", organization="Ministry X",
                country="Egypt", deadline="2026-12-01", publication_date="2026-10-01",
                category="Software and IT Training", summary="Train staff.", qualification="possible")
    data.update(kw)
    return RawExtraction(**data)


def hit(i=1, url=None):
    return {"title": f"T{i}", "url": url or f"https://portal{i}.org/t", "content": "text", "query": "q"}


def run_pipeline(hits, extractions, send=None, store=None):
    store = store or TenderStore(":memory:")
    it = iter(extractions)
    report = pipeline.run(lambda q: hits, lambda h: next(it), store, send_email=send, today=TODAY,
                          queries=[("Egypt", "q")])
    return report, store
