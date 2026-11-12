"""Agent 5 page: campaign brief (form OR chat), review/edit screen, manual approval. Mounted by app/main.py.

The page keeps only ONE thing in the session: the id of the campaign being worked on (`a5_tid`). Everything
else is read from the service's checkpoint each time, so the screen can never disagree with what is saved."""
from __future__ import annotations

from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from app import chat_ui
from src.agent5 import channels, config, pdf_export

from src.agent5.courses import CourseError, course_options
from src.agent5.intake import LANG_OPTIONS, OBJECTIVE_OPTIONS, budget_parser, build_intake
from src.agent5.schemas import Brief
from src.agent5.service import CampaignError, Snapshot, build_default_service

AGENT = "AI Marketing"           # the name in the sidebar; also the key chat_ui uses
STATUS_TEXT = {"awaiting_approval": "waiting for your approval", "approved": "approved", "rejected": "rejected",
               "drafting": "unfinished"}


@st.cache_resource      # build the service once; Streamlit re-runs the script on every click
def get_service():
    return build_default_service()


def _options() -> list[tuple[str, str]]:
    """The approved courses Agent 3 has saved. An unreadable database means 'none', not a crash."""
    try:
        return course_options()
    except Exception:
        return []


def _flow():
    return build_intake(_options())


def _step_name(key: str) -> str:
    return "the campaign strategy" if key == "strategy" else channels.get_spec(key).name["en"]


def _start(service, brief: Brief) -> None:
    """Same call for both modes: whatever collected the answers, the Brief is identical."""
    box = st.empty()
    try:
        with st.spinner("Writing your campaign (a minute or more on Groq's free tier)..."):
            snap = service.start(brief, on_progress=lambda key: box.info(f"Writing {_step_name(key)}..."))
    except CourseError as exc:
        box.empty()
        st.error(str(exc))
        return
    box.empty()
    _open(snap.thread_id)
    st.rerun()

def _make_pdf(snap: Snapshot, approved: bool) -> tuple[str, bytes]:
    """(file name, bytes) of the campaign PDF. Files are kept per campaign, so two campaigns never overwrite each other."""
    path = pdf_export.export_pdf(snap.campaign, approved=approved, out_dir=config.OUTPUT_DIR / snap.thread_id,
                                 approved_at=snap.approved_at)
    return Path(path).name, Path(path).read_bytes()


@st.cache_data(show_spinner="Creating the PDF...")
def _approved_pdf(thread_id: str, approved_at: str, _snap: Snapshot) -> tuple[str, bytes]:
    """An approved campaign never changes, so its PDF is made once per approval (the _snap argument is not hashed)."""
    return _make_pdf(_snap, approved=True)
def _open(thread_id: str | None) -> None:
    st.session_state["a5_tid"] = thread_id
    st.session_state["a5_ver"] = st.session_state.get("a5_ver", 0) + 1       # fresh widget keys = fresh text boxes


# ---------------------------------------------------------------- the form
def _form(service, options: list[tuple[str, str]]) -> None:
    platform_options = channels.options("en")
    names = dict(platform_options)
    with st.form("a5_form"):
        course = st.selectbox("1. Which approved course?", [k for k, _ in options], key="a5_course",
                              format_func=dict(options).get)
        audience = st.text_input("2. Who is the target audience?", key="a5_audience", max_chars=config.MAX_AUDIENCE_CHARS,
                                 placeholder="e.g. Hospital nurses new to coding")
        platforms = st.multiselect("3. Which platforms?", [k for k, _ in platform_options], key="a5_platforms",
                                   format_func=names.get)
        objective = st.selectbox("4. Campaign objective", [k for k, _ in OBJECTIVE_OPTIONS], key="a5_objective",
                                 format_func=dict(OBJECTIVE_OPTIONS).get)
        budget = st.text_input("5. Budget (optional)", key="a5_budget",
                               placeholder=f"e.g. 5000 or 800 USD (default currency {config.DEFAULT_CURRENCY})")
        offer = st.text_input("6. Offer (optional)", key="a5_offer", max_chars=config.MAX_OFFER_CHARS,
                              help="Only a real offer. The AI repeats it exactly and never invents discounts.")
        cta = st.text_input("7. Call to action (optional)", key="a5_cta", max_chars=config.MAX_CTA_CHARS,
                            help="If empty, you get 3 suggestions to choose from.")
        language = st.selectbox("Language", [k for k, _ in LANG_OPTIONS], key="a5_language",
                                format_func=dict(LANG_OPTIONS).get)
        submitted = st.form_submit_button("Generate campaign")
    if not submitted:
        return
    try:
        amount, currency = budget_parser(budget) if budget.strip() else (None, config.DEFAULT_CURRENCY)
        brief = Brief(course_id=course, audience=audience, channels=platforms, objective=objective, budget=amount,
                      currency=currency, offer=offer.strip() or None, cta=cta.strip() or None, language=language)
    except ValueError as exc:                                # pydantic's ValidationError is a ValueError
        st.error(_friendly(exc))
        return
    _start(service, brief)


def _friendly(exc: ValueError) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        return f"Please check the form: {'.'.join(str(p) for p in first['loc'])} - {first['msg']}"
    return str(exc)


def _chat(service) -> None:
    if chat_ui.ready(AGENT):
        _start(service, chat_ui.take_result(AGENT))
    chat_ui.render_chat(AGENT)


# ---------------------------------------------------------------- the review screen
def _key(snap: Snapshot, kind: str, *parts) -> str:
    return "_".join(["a5", kind, snap.thread_id, str(st.session_state.get("a5_ver", 0)), *map(str, parts)])


def _edits(snap: Snapshot):
    """Every text box whose content differs from what is saved: (channel, variation, part, text) or strategy."""
    out = []
    text = st.session_state.get(_key(snap, "strategy"))
    if text is not None and text.strip() != snap.campaign.strategy.text.strip():
        out.append(("strategy", text))
    for content in snap.campaign.channels:
        spec = channels.get_spec(content.channel)
        for i, variation in enumerate(content.variations, 1):
            for label in spec.labels:
                new = st.session_state.get(_key(snap, "part", content.channel, i, label))
                if new is not None and new.strip() != variation.parts.get(label, "").strip():
                    out.append((content.channel, i, label, new))
    return out


def _save(service, snap: Snapshot) -> Snapshot:
    """Send the changed text boxes to the service. Each edit is checked by the same validators as model text."""
    for edit in _edits(snap):
        if edit[0] == "strategy":
            snap = service.edit_strategy(snap.thread_id, edit[1])
        else:
            snap = service.edit_part(snap.thread_id, *edit)
    return snap


def _regenerate(service, snap: Snapshot, target: str) -> None:
    box = st.empty()
    with st.spinner("Rewriting..."):
        snap = _save(service, snap)             # keep what the reviewer typed in the parts that stay
        service.regenerate(snap.thread_id, target, on_progress=lambda key: box.info(f"Writing {_step_name(key)}..."))
    box.empty()
    _open(snap.thread_id)               # new version number: the text boxes show the new text
    st.rerun()


def _editable_review(service, snap: Snapshot) -> None:
    campaign = snap.campaign
    if snap.note:
        st.warning(snap.note)
    if snap.problems:
        st.error("This campaign cannot be approved yet. Edit the text or regenerate that part:")
        st.markdown("\n".join(f"- {problem}" for problem in snap.problems))
    st.markdown("### Campaign strategy")
    st.text_area("Strategy", campaign.strategy.text, key=_key(snap, "strategy"), height=320, label_visibility="collapsed")
    for warning in campaign.strategy.warnings:
        st.warning(warning)
    if st.button("Regenerate the strategy", key=_key(snap, "rg", "strategy")):
        _regenerate(service, snap, "strategy")
    for content in campaign.channels:
        spec = channels.get_spec(content.channel)
        st.markdown(f"### {spec.name['en']}")
        for warning in content.warnings:
            st.warning(warning)
        for i, variation in enumerate(content.variations, 1):
            st.markdown(f"**Variation {i}**")
            for part in spec.parts:
                st.text_area(f"{part.label} (max {part.max_chars} characters)", variation.parts.get(part.label, ""),
                             key=_key(snap, "part", content.channel, i, part.label),
                             height=150 if part.label in ("BODY", "PRIMARY_TEXT") else 70)
            for warning in variation.warnings:
                st.warning(warning)
        if st.button(f"Regenerate {spec.name['en']}", key=_key(snap, "rg", content.channel)):
            _regenerate(service, snap, content.channel)
    st.divider()
    st.caption("Your edits are checked by the same rules as the AI text. Nothing is sent or published by this page.")
    reason = st.text_input("Reason for rejecting (optional)", key=_key(snap, "reason"))
    c1, c2, c3 = st.columns(3)
    if c1.button("Approve", type="primary", key=_key(snap, "approve")):
        _act(service, snap, lambda s: service.approve(s.thread_id))
    if c2.button("Save my edits", key=_key(snap, "save")):
        _act(service, snap, lambda s: s)
    if c3.button("Reject", key=_key(snap, "reject")):
        _act(service, snap, lambda s: service.reject(s.thread_id, reason), save=False)
    c4, c5 = st.columns(2)
    if c4.button("Preview draft PDF", key=_key(snap, "preview")):
        _preview(service, snap)
    if c5.button("Regenerate everything", key=_key(snap, "rg", "all")):
        _regenerate(service, snap, "all")
    preview = st.session_state.get("a5_preview")
    if preview and preview[0] == (snap.thread_id, st.session_state.get("a5_ver", 0)):
        st.download_button("Download draft PDF", preview[2], file_name=preview[1], mime="application/pdf",
                           key=_key(snap, "dl_draft"))
def _preview(service, snap: Snapshot) -> None:
    """A DRAFT PDF of what is on screen (typed edits are saved first). Handy for reading on paper."""
    try:
        snap = _save(service, snap)
        name, data = _make_pdf(snap, approved=False)
    except Exception as exc:                         # e.g. WeasyPrint's system libraries are missing
        st.error(f"The PDF could not be created: {exc}")
        return
    st.session_state["a5_preview"] = ((snap.thread_id, st.session_state.get("a5_ver", 0)), name, data)
def _act(service, snap: Snapshot, action, *, save: bool = True) -> None:
    """Save the edits first, then do the action on the saved version."""
    try:
        action(_save(service, snap) if save else snap)
    except CampaignError as exc:
        st.error(str(exc))
        return
    _open(snap.thread_id)
    st.rerun()


def _final_review(snap: Snapshot) -> None:
    if snap.status == "rejected":
        st.info("Rejected." + (f" Reason: {snap.reject_reason}" if snap.reject_reason else ""))
        return
    st.success(f"Approved at {snap.approved_at}. Copy each message and publish it yourself: this page never posts or sends.")
    try:
        name, data = _approved_pdf(snap.thread_id, snap.approved_at, snap)
    except Exception as exc:                         # the campaign text below is still usable
        st.error(f"The PDF could not be created: {exc}")
    else:
        st.download_button("Download the PDF", data, file_name=name, mime="application/pdf",
                           key=f"a5_dl_{snap.thread_id}")
    campaign = snap.campaign
    st.markdown("### Campaign strategy")
    st.markdown(campaign.strategy.text)
    for content in campaign.channels:
        spec = channels.get_spec(content.channel)
        st.markdown(f"### {spec.name['en']}")
        for i, variation in enumerate(content.variations, 1):
            st.markdown(f"**Variation {i}**")
            for part in spec.parts:
                if variation.parts.get(part.label):
                    st.caption(part.label)
                    st.code(variation.parts[part.label], language=None, wrap_lines=True)

def _review(service, snap: Snapshot) -> None:
    brief = snap.campaign.brief if snap.campaign else None
    if brief:
        st.subheader(snap.campaign.course.title)
        st.caption(f"Objective: {brief.objective.value} | Audience: {brief.audience} | "
                   f"Language: {dict(LANG_OPTIONS)[brief.language]} | Status: {STATUS_TEXT.get(snap.status, snap.status)}")
    if snap.status == "awaiting_approval" and snap.campaign:
        _editable_review(service, snap)
    elif snap.campaign:
        _final_review(snap)
    else:
        st.error("This campaign was not finished. Start a new one.")


def _recent(service) -> None:
    snaps = [s for s in service.recent() if s.campaign]
    if not snaps:
        return
    with st.expander(f"Earlier campaigns ({len(snaps)})"):
        for s in snaps:
            title = s.campaign.course.title
            st.button(f"{title} - {STATUS_TEXT.get(s.status, s.status)}", key=f"a5_open_{s.thread_id}",
                      on_click=_open, args=(s.thread_id,))


def _new_campaign() -> None:
    """Button callback: back to the brief screen. In chat mode also start a clean conversation."""
    _open(None)
    if chat_ui.is_active(AGENT):
        chat_ui.begin(AGENT, _flow)


def render() -> None:
    st.subheader("AI Marketing Campaigns")
    try:
        service = get_service()
    except RuntimeError as exc:                     # e.g. GROQ_API_KEY missing: say so instead of a stack trace
        st.error(str(exc))
        return
    tid = st.session_state.get("a5_tid")
    snap = service.snapshot(tid) if tid else None
    if snap is not None:
        st.button("← New campaign", on_click=_new_campaign)
        _review(service, snap)
        return
    options = _options()
    if not options:
        st.info("There is no approved curriculum yet. Approve one in **Curriculum Research** first: "
                "marketing only promotes approved courses.")
        _recent(service)
        return
    mode = chat_ui.mode_gate(AGENT, _flow)            # Form / Chat buttons
    if mode is None:
        _recent(service)
        return
    _form(service, options) if mode == chat_ui.FORM else _chat(service)
    _recent(service)