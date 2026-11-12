"""Agent 3 page: intake (form OR chat), review screen, PDF download. Mounted by app/main.py."""
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from app import chat_ui
from src.agent3.intake import build_intake
from src.agent3.schemas import CurriculumRequest, SkillLevel
from src.agent3.service import build_default_service

AGENT = "Curriculum Research"        # the name in the sidebar; also the key chat_ui uses


@st.cache_resource  # Streamlit re-runs this script on every click; build the graph only once
def get_service():
    return build_default_service()


def show(resp) -> None:
    if resp.status == "failed":
        st.error("Could not produce a valid curriculum.")
        st.write(resp.errors)
        return
    cur, al = resp.curriculum, resp.alignment
    st.subheader(cur.title)
    st.write("**Objectives:**", cur.objectives)
    st.write("**Prerequisites:**", cur.prerequisites)
    st.table([{"Module": m.title, "Hours": m.hours, "Topics": "; ".join(m.topics),
               "Practical": m.practical_exercise, "Sources": ", ".join(m.source_ids)} for m in cur.modules])
    st.write("**Assessments:**", [f"{a.name} ({a.type}): {a.description}" for a in cur.assessments])
    st.write("**Capstone:**", cur.capstone_project)
    st.subheader("Accreditation-alignment report")
    if al.items:
        st.metric("Coverage score", f"{al.coverage_percent}%")
        st.table([{"Requirement": i.requirement, "Status": i.status.value, "Evidence": i.evidence or "-",
                   "Source": i.source, "Note": i.note} for i in al.items])
    else:
        st.info(al.summary_note)
    st.caption(al.disclaimer)
    with st.expander(f"Web sources used ({len(resp.sources)})"):
        for src in resp.sources:
            st.markdown(f"**[{src.id}]** ({src.kind}) [{src.title}]({src.url}) - retrieved {src.retrieved_at}")


def _generate(service, req: CurriculumRequest) -> None:
    """Same call for both modes: whatever collected the answers, the request is identical."""
    with st.spinner("Searching the web and drafting..."):
        st.session_state["resp"] = service.start(req)


def _form(service) -> None:
    with st.form("intake"):
        title = st.text_input("What course would you like to create?")
        audience = st.text_input("Who is the target audience?")
        level = st.selectbox("Intended skill level", [l.value for l in SkillLevel])
        outcomes = st.text_area("Expected learning outcomes (one per line)")
        hours = st.number_input("How many training hours are available?", min_value=1, max_value=500, value=20)
        industry = st.text_input("Industry (optional)")
        country = st.text_input("Country (optional)")
        framework = st.text_input("Industry or accreditation framework to consider (optional)")
        assessments = st.text_area("Practical projects and assessments required (optional)")
        submitted = st.form_submit_button("Research and generate")

    if submitted:
        try:
            req = CurriculumRequest(
                course_title=title, target_audience=audience, skill_level=SkillLevel(level),
                learning_outcomes=[o.strip() for o in outcomes.splitlines() if o.strip()],
                total_hours=int(hours), industry=industry.strip() or None, country=country.strip() or None,
                framework=framework.strip() or None, required_assessments=assessments.strip() or None)
        except ValidationError as e:
            st.error(f"Please check the form: {e.errors()[0]['loc'][0]} - {e.errors()[0]['msg']}")
        else:
            _generate(service, req)


def _new_chat() -> None:
    """Button callback: forget the shown result and start a clean conversation."""
    st.session_state["resp"] = None
    chat_ui.begin(AGENT, build_intake)


def _chat(service, resp) -> None:
    if resp is not None:        # the conversation is hidden while a result is on screen
        st.button("New curriculum (chat)", on_click=_new_chat)
        return
    if chat_ui.ready(AGENT):
        _generate(service, chat_ui.take_result(AGENT))
        st.rerun()
    chat_ui.render_chat(AGENT)


def _review(service, resp) -> None:
    if resp.status == "in_review":
        feedback = st.text_area("Reviewer feedback (required to request changes)")
        c1, c2, c3 = st.columns(3)
        if c1.button("Approve"):
            st.session_state["resp"] = service.review(resp.thread_id, approve=True)
            st.rerun()
        if c2.button("Request changes"):
            if feedback.strip():
                with st.spinner("Searching again and revising..."):
                    st.session_state["resp"] = service.review(resp.thread_id, approve=False, feedback=feedback)
                st.rerun()
            else:
                st.warning("Write what should change first.")
        if c3.button("Preview draft PDF"):
            path = service.preview_pdf(resp.thread_id)
            st.download_button("Download draft PDF", Path(path).read_bytes(), file_name=Path(path).name)
    elif resp.status == "approved" and resp.pdf_path:
        st.success("Approved.")
        st.download_button("Download approved PDF", Path(resp.pdf_path).read_bytes(),
                           file_name=Path(resp.pdf_path).name)


def render() -> None:
    st.subheader("Curriculum Research & Accreditation Alignment")
    service = get_service()
    mode = chat_ui.mode_gate(AGENT, build_intake)        # Form / Chat buttons
    if mode is None:
        return
    if mode == chat_ui.FORM:
        _form(service)
    else:
        _chat(service, st.session_state.get("resp"))

    resp = st.session_state.get("resp")                  # the result and review look the same in both modes
    if resp:
        show(resp)
        _review(service, resp)