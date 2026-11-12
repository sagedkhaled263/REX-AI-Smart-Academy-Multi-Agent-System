"""Agent 2 page: run the RFP research, browse the tender database, manage statuses and alerts."""
from datetime import date

import streamlit as st

from app import chat_ui
from src.agent2 import config, notify, pipeline
from src.agent2.intake import build_intake
from src.agent2.schemas import SearchPrefs, Status
from src.agent2.store import TenderStore


AGENT = "Tender Research"        # the name in the sidebar; also the key chat_ui uses


@st.cache_resource  # Streamlit re-runs this script on every click; open the database once
def get_store() -> TenderStore:
    return TenderStore()


def show_alerts(store: TenderStore) -> None:
    pending = store.pending_alerts()
    if not pending:
        st.caption("No new alerts.")
        return
    egypt = [t for t in pending if t["country"] == config.FLAG_IMMEDIATELY]
    if egypt:
        st.error(f"{len(egypt)} new Egypt opportunity(ies) flagged for immediate review.")
    if len(pending) > len(egypt):
        st.info(f"{len(pending) - len(egypt)} new Saudi Arabia opportunity(ies) added to the monitored pipeline.")
    for t in pending:
        st.markdown(f"- **{t['country']}** - [{t['title']}]({t['submission_url']}) ({t['organization']})")
    if st.button("Mark alerts as seen"):
        store.acknowledge_alerts()
        st.rerun()


def show_report(report) -> None:
    if report.scope:
        st.caption(f"Searched for: {report.scope}")
    st.success(f"{len(report.new)} new tender(s) from {report.analyzed} analysed result(s). "
               f"Email: {report.email}.")
    if report.rejected:
        st.caption("Filtered out: " + ", ".join(f"{k} ({v})" for k, v in report.rejected.items()))
    if report.seen_before:
        st.caption(f"Skipped {report.seen_before} page(s) already judged in the last {config.SEEN_TTL_DAYS} days.")
    if report.stopped:
        st.error(f"Run stopped early: {report.stopped}. The remaining results were not analysed.")
    for e in report.errors:
        st.warning(e)


def show_debug(report) -> None:
    """Every result the search found, with the model's reading and why it was kept or filtered out."""
    with st.expander(f"Debug: all {len(report.trace)} search results (before filtering)", expanded=True):
        if not report.trace:
            st.caption("Nothing was found.")
            return
        verdicts = sorted({r["verdict"] for r in report.trace})
        pick = st.multiselect("Show verdicts", verdicts, default=verdicts, key="agent2_dbg_verdicts")
        st.dataframe([r for r in report.trace if r["verdict"] in pick], use_container_width=True,
                     column_config={"url": st.column_config.LinkColumn("url")})


def _search(store: TenderStore, prefs: SearchPrefs, rescan: bool) -> None:
    """Same call for both modes: whatever collected the answers, the preferences are identical."""
    try:
        search_fn, extract_fn, _ = pipeline.build_default()
    except RuntimeError as exc:  # missing API key
        st.error(str(exc))
        return
    bar = st.progress(0.0, text=f"Searching: {prefs.describe()}...")
    try:
        report = pipeline.run(search_fn, extract_fn, store, rescan=rescan, prefs=prefs,
                              progress=lambda i, n: bar.progress(i / n, text=f"Analysing results {i}/{n}..."))
    except Exception as exc:
        bar.empty()
        st.error(f"Search failed: {exc}")
        return
    bar.empty()
    st.session_state["agent2_report"] = report   # survives the rerun below, so the result stays visible
    st.rerun()


def _form(store: TenderStore, rescan: bool) -> None:
    # The brief's discovery questions (section 10). Every answer is optional: empty or "doesn't matter" = search
    # everything. Narrow answers mean fewer searches and fewer pages for the model to read, i.e. fewer tokens.
    with st.form("agent2_questions"):
        st.markdown("**Before I search** - answer what you know. Leave a question empty (or write *doesn't matter*) "
                    "and I search everything for it.")
        countries = st.multiselect("Which country should we search in?", list(config.COUNTRIES),
                                   placeholder="Doesn't matter - search both")
        categories = st.multiselect("What educational or training categories are relevant?", list(config.CATEGORIES),
                                    placeholder="Doesn't matter - all categories")
        focus = st.text_input("Are there particular organizations or sectors to prioritize?",
                              placeholder="e.g. a ministry, a university, banking - or leave empty")
        eligibility = st.text_input("What eligibility requirements must be satisfied?",
                                    placeholder="e.g. locally registered company, accredited trainers - or leave empty")
        c1, c2 = st.columns(2)
        deadline_from = c1.date_input("Deadline range: from", value=None)
        deadline_until = c2.date_input("Deadline range: until", value=None)
        submitted = st.form_submit_button("Search for new tenders now", type="primary")
    if submitted:
        if deadline_from and deadline_until and deadline_from > deadline_until:
            st.error("The deadline range starts after it ends.")
            return
        _search(store, SearchPrefs(countries=countries, categories=categories, focus=focus, eligibility=eligibility,
                                   deadline_from=deadline_from, deadline_until=deadline_until), rescan)


def _chat(store: TenderStore, rescan: bool) -> None:
    if chat_ui.ready(AGENT):
        _search(store, chat_ui.take_result(AGENT), rescan)      # a fresh conversation starts for the next search
    chat_ui.render_chat(AGENT)


def run_section(store: TenderStore) -> None:
    st.checkbox("Debug: show every result found, before filtering", key="agent2_debug")
    rescan = st.checkbox("Re-read pages already judged recently (uses more model tokens)", key="agent2_rescan")
    mode = chat_ui.mode_gate(AGENT, build_intake)        # Form / Chat buttons
    if mode == chat_ui.FORM:
        _form(store, rescan)
    elif mode == chat_ui.CHAT:
        _chat(store, rescan)
    if report := st.session_state.get("agent2_report"):
        show_report(report)
        if st.session_state.get("agent2_debug"):
            show_debug(report)


def render() -> None:
    st.subheader("Educational RFP & Tender Research")
    store = get_store()
    st.caption(f"Scope: {' and '.join(config.COUNTRIES)} only. Egypt is flagged for immediate review; "
               f"Saudi Arabia goes to the monitored pipeline.")
    show_alerts(store)
    st.divider()
    run_section(store)
    st.divider()

    c1, c2, c3, c4 = st.columns(4)
    country = c1.selectbox("Country", ["All", *config.COUNTRIES])
    status = c2.selectbox("Status", ["All", *[s.value for s in Status]])
    category = c3.selectbox("Category", ["All", *config.CATEGORIES])
    text = c4.text_input("Search title / issuer / summary")
    expired = st.checkbox("Include expired")
    rows = store.search(None if country == "All" else country, None if status == "All" else status,
                        None if category == "All" else category, text or None, expired,
                        date.today().isoformat())

    st.metric("Opportunities", len(rows))
    if not rows:
        st.info("Nothing here yet. Run a search, or relax the filters.")
        return
    st.dataframe([{"Title": r["title"], "Issuer": r["organization"], "Country": r["country"],
                   "Deadline": r["deadline"] or "not stated", "Category": r["category"],
                   "May qualify": r["qualification"], "Status": r["status"], "Link": r["submission_url"]}
                  for r in rows], use_container_width=True,
                 column_config={"Link": st.column_config.LinkColumn()})

    for r in rows:
        with st.expander(f"{r['country']} - {r['title']}"):
            st.write(r["summary"])
            st.write(f"**Issuer:** {r['organization']}  |  **Published:** {r['publication_date'] or 'not stated'}"
                     f"  |  **Deadline:** {r['deadline'] or 'not stated'}")
            st.write(f"**Eligibility:** {r['eligibility']}")
            st.write(f"**Academy may qualify:** {r['qualification']} - {r['qualification_reason']}")
            st.write("**Documents:**", r["documents"] or "none listed")
            st.markdown(f"[Open the tender page]({r['submission_url']})  \nFound via: `{r['query']}` on {r['discovered_at']}")
            new = st.selectbox("Status", [s.value for s in Status], key=f"st_{r['id']}",
                               index=[s.value for s in Status].index(r["status"]))
            if new != r["status"]:
                store.set_status(r["id"], Status(new))
                st.rerun()
