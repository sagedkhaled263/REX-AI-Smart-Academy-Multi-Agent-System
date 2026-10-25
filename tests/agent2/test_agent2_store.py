from src.agent2.schemas import Status
from src.agent2.store import TenderStore
from tests.agent2.helpers_agent2 import hit, raw, run_pipeline

# ---- store ----
def test_store_filters_status_update_and_alerts():
    report, store = run_pipeline([hit(1), hit(2)], [raw(title="Zeta"), raw(title="B", country="Saudi Arabia")])
    assert [r["country"] for r in store.search(country="Saudi Arabia")] == ["Saudi Arabia"]
    assert len(store.search(text="Zeta")) == 1
    assert [a["country"] for a in store.pending_alerts()][0] == "Egypt"  # Egypt first
    tid = store.search(country="Egypt")[0]["id"]
    store.set_status(tid, Status.DISMISSED)
    assert store.search(status="dismissed")[0]["id"] == tid
    store.acknowledge_alerts()
    assert store.pending_alerts() == []


def test_expired_tenders_hidden_by_default_in_dashboard_search():
    store = TenderStore(":memory:")
    run_pipeline([hit(1)], [raw(deadline="2026-10-24")], store=store)
    assert len(store.search(today="2026-10-25")) == 0
    assert len(store.search(today="2026-10-25", include_expired=True)) == 1


