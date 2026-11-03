"""Agent 2 as a LangGraph workflow."""
from src.agent2.graph import build_graph
from src.agent2.schemas import SearchPrefs
from src.agent2.service import Agent2Service
from src.agent2.store import TenderStore
from tests.agent2.helpers_agent2 import TODAY, hit, raw


def test_the_graph_has_the_expected_steps():
    drawn = build_graph(lambda q: [], lambda h: raw(), TenderStore(":memory:"), today=TODAY).get_graph()
    assert {"search", "prefilter", "extract", "judge", "notify"} <= set(drawn.nodes)
    edges = {(e.source, e.target) for e in drawn.edges}
    assert ("search", "prefilter") in edges and ("extract", "judge") in edges and ("judge", "notify") in edges
    assert ("prefilter", "extract") in edges and ("prefilter", "notify") in edges     # nothing to read: skip the model


def test_when_every_result_is_skipped_the_model_is_never_called():
    called = []
    homepage = hit(1, "https://portal.org/")      # a website homepage: never a tender notice, so no model call
    graph = build_graph(lambda q: [homepage], lambda h: called.append(h), TenderStore(":memory:"), today=TODAY)
    report = graph.invoke({"prefs": SearchPrefs(), "queries": [("Egypt", "q")], "rescan": False})["report"]
    assert called == [] and report.searched == 1 and report.analyzed == 0 and report.email == "no new tenders"


def test_progress_is_reported_per_page():
    ticks = []
    store = TenderStore(":memory:")
    it = iter([raw(title="A"), raw(title="B", country="Saudi Arabia")])
    graph = build_graph(lambda q: [hit(1), hit(2)], lambda h: next(it), store, today=TODAY,
                        progress=lambda i, n: ticks.append((i, n)))
    report = graph.invoke({"prefs": SearchPrefs(), "queries": [("Egypt", "q")], "rescan": False})["report"]
    assert ticks == [(1, 2), (2, 2)] and len(report.new) == 2


def test_the_service_runs_a_search_and_keeps_the_tenders():
    store = TenderStore(":memory:")
    sent = []
    service = Agent2Service(lambda q: [hit(1)], lambda h: raw(title="Training tender"), store, send_email=sent.append)
    report = service.search(SearchPrefs(countries=["Egypt"]))
    assert [t.title for t in report.new] == ["Training tender"] and len(store.search()) == 1 and len(sent) == 1
    assert service.search(SearchPrefs(countries=["Egypt"])).seen_before == 1       # the same page is not read twice
