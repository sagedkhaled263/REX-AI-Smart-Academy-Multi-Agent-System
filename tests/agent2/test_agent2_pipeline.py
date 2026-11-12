from datetime import timedelta

import pytest

from src.agent2 import config, pipeline
from src.agent2.schemas import Status
from src.agent2.store import TenderStore
from tests.agent2.helpers_agent2 import TODAY, hit, raw, run_pipeline

# ---- pipeline ----
def test_pipeline_end_to_end_status_rules_and_filtering():
    hits = [hit(1), hit(2), hit(3), hit(4), hit(5)]
    ex = [raw(title="Egypt tender"),
          raw(title="Saudi tender", country="Riyadh, Saudi Arabia"),
          raw(title="US tender", country="USA"),
          raw(title="Old tender", deadline="2025-01-01"),
          raw(title="Egypt tender")]  # duplicate of the first
    sent = []
    report, store = run_pipeline(hits, ex, send=sent.append)
    assert [t.title for t in report.new] == ["Egypt tender", "Saudi tender"]
    assert report.rejected == {"outside Egypt/Saudi Arabia": 1, "expired": 1, "duplicate": 1}
    by_country = {t.country: t.status for t in report.new}
    assert by_country == {"Egypt": Status.FLAGGED, "Saudi Arabia": Status.MONITORED}
    assert len(store.search()) == 2 and not any(r["country"] == "United States" for r in store.search())
    assert len(sent) == 1 and sent[0]["Subject"].startswith("[URGENT]")
    assert report.email.startswith("sent")


def test_submission_url_comes_from_the_search_hit_not_the_model():
    report, _ = run_pipeline([hit(1, "https://real.org/t")], [raw()])
    assert report.new[0].submission_url == "https://real.org/t"


def test_rerun_does_not_duplicate_or_realert():
    store = TenderStore(":memory:")
    run_pipeline([hit(1)], [raw()], store=store)
    sent = []
    report, _ = run_pipeline([hit(1)], [raw()], send=sent.append, store=store)
    assert report.new == [] and report.seen_before == 1 and sent == []   # same URL: skipped before the model
    assert len(store.search()) == 1


def test_same_tender_on_a_new_url_is_still_caught_as_duplicate():
    store = TenderStore(":memory:")
    run_pipeline([hit(1)], [raw()], store=store)
    report, _ = run_pipeline([hit(2)], [raw()], store=store)
    assert report.new == [] and report.rejected == {"duplicate": 1}


def test_extraction_error_skips_one_result_only():
    store = TenderStore(":memory:")

    def extract(h):
        if h["title"] == "T1":
            raise ValueError("bad json")
        return raw()
    report = pipeline.run(lambda q: [hit(1), hit(2)], extract, store, today=TODAY, queries=[("Egypt", "q")])
    assert len(report.new) == 1 and len(report.errors) == 1


def test_invalid_qualification_value_becomes_unknown():
    report, _ = run_pipeline([hit(1)], [raw(qualification="definitely!")])
    assert report.new[0].qualification == "unknown"




def test_missing_issuer_keeps_the_tender_with_not_stated():
    report, store = run_pipeline([hit(1)], [raw(organization=None)])
    assert [t.organization for t in report.new] == ["Not stated (portal1.org)"]


def test_daily_token_limit_stops_the_run_and_skips_the_rest():
    err = RuntimeError("Error code: 429 - Rate limit reached on tokens per day (TPD): Please try again in 10m43.68s.")
    calls = []

    def extract(h):
        calls.append(h["url"])
        raise err
    store = TenderStore(":memory:")
    report = pipeline.run(lambda q: [hit(i) for i in range(1, 6)], extract, store, today=TODAY,
                          queries=[("Egypt", "q")])
    assert report.stopped == "Groq daily token limit reached; try again in 10m43.68s"
    assert len(calls) < 5 and report.new == []
    assert all(r["verdict"].startswith("not analysed") for r in report.trace)


def test_per_minute_429_is_not_treated_as_daily_limit():
    assert pipeline.daily_limit_message(RuntimeError("Error code: 429 - on tokens per minute (TPM)")) is None


def test_per_minute_429_is_retried_once(monkeypatch):
    monkeypatch.setattr(pipeline.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def extract(h):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("Error code: 429 - Rate limit reached on tokens per minute (TPM)")
        return raw()
    report = pipeline.run(lambda q: [hit(1)], extract, TenderStore(":memory:"), today=TODAY, queries=[("Egypt", "q")])
    assert calls["n"] == 2 and len(report.new) == 1 and not report.errors


def test_daily_429_is_not_retried(monkeypatch):
    monkeypatch.setattr(pipeline.time, "sleep", lambda s: pytest.fail("must not wait"))
    calls = {"n": 0}

    def extract(h):
        calls["n"] += 1
        raise RuntimeError("Error code: 429 - on tokens per day (TPD). Please try again in 5m.")
    report = pipeline.run(lambda q: [hit(1)], extract, TenderStore(":memory:"), today=TODAY, queries=[("Egypt", "q")])
    assert calls["n"] == 1 and report.stopped


def test_pages_already_judged_are_not_sent_to_the_model_again():
    store = TenderStore(":memory:")
    calls = []

    def extract(h):
        calls.append(h["url"])
        return raw(is_tender=False)          # rejected -> remembered
    pipe = lambda **kw: pipeline.run(lambda q: [hit(1)], extract, store, today=TODAY, queries=[("Egypt", "q")], **kw)
    first = pipe()
    assert len(calls) == 1 and first.seen_before == 0
    second = pipe()
    assert len(calls) == 1 and second.seen_before == 1
    assert second.trace[0]["verdict"].startswith("skipped: seen before")
    pipe(rescan=True)
    assert len(calls) == 2


def test_stored_tenders_and_prefiltered_pages_cost_no_model_call():
    calls = []
    store = TenderStore(":memory:")
    run_pipeline([hit(1)], [raw()], store=store)            # stores https://portal1.org/t
    report = pipeline.run(lambda q: [hit(1), hit(2, url="https://site.org/blog/post"), hit(3, url="https://site.org")],
                          lambda h: calls.append(h) or raw(), store, today=TODAY, queries=[("Egypt", "q")])
    assert calls == [] and report.seen_before == 1
    assert report.rejected == {"skipped before model: blog / news / course catalogue page": 1,
                               "skipped before model: website homepage": 1}


def test_errors_are_not_remembered_so_they_are_retried():
    store = TenderStore(":memory:")

    def boom(h):
        raise RuntimeError("network down")
    pipeline.run(lambda q: [hit(1)], boom, store, today=TODAY, queries=[("Egypt", "q")])
    assert store.seen_urls(TODAY.isoformat()) == {}


def test_stored_tender_pages_are_read_again_after_the_memory_expires():
    store = TenderStore(":memory:")
    run_pipeline([hit(1)], [raw()], store=store)             # discovered on TODAY
    url = hit(1)["url"]
    assert url in store.seen_urls(TODAY.isoformat())
    later = (TODAY + timedelta(days=config.SEEN_TTL_DAYS)).isoformat()
    assert url not in store.seen_urls(later)


def test_answers_filter_results_and_are_not_remembered_as_rejections():
    from src.agent2.schemas import SearchPrefs
    store = TenderStore(":memory:")
    prefs = SearchPrefs(categories=["Technical Training"])
    report = pipeline.run(lambda q: [hit(1)], lambda h: raw(), store, today=TODAY, queries=[("Egypt", "q")],
                          prefs=prefs)                      # raw() is "Software and IT Training"
    assert report.new == [] and report.rejected == {"outside your selected categories": 1}
    assert report.trace[0]["verdict"].startswith("filtered by your answers")
    assert report.scope == "Technical Training"
    # asking again with different answers must re-read that page, not skip it as 'seen'
    again = pipeline.run(lambda q: [hit(1)], lambda h: raw(), store, today=TODAY, queries=[("Egypt", "q")])
    assert again.seen_before == 0 and len(again.new) == 1


def test_priority_organizations_are_read_first_and_eligibility_reaches_the_model():
    from src.agent2.schemas import SearchPrefs
    seen_order, must = [], []

    def extract(h):
        seen_order.append(h["title"])
        must.append(h.get("must_meet"))
        return raw(is_tender=False)
    hits = [{**hit(1), "title": "Hotel catering"}, {**hit(2), "title": "Ministry of Education training"}]
    pipeline.run(lambda q: hits, extract, TenderStore(":memory:"), today=TODAY, queries=[("Egypt", "q")],
                 prefs=SearchPrefs(focus="education", eligibility="ISO certified"))
    assert seen_order[0] == "Ministry of Education training"
    assert all("ISO certified" in m for m in must)
