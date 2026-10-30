"""Agent 4 page: request (form OR chat), review/edit screen, PDF download, optional email. Mounted by app/main.py."""
from __future__ import annotations

from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from app import chat_ui
from src.agent4 import config
from src.agent4.adapters import course_from_agent3
from src.agent4.history import Agent3Record, list_agent3_history
from src.agent4.intake import build_intake, example_json
from src.agent4.schemas import CourseInfo, DocRequest, Document, ModuleInfo
from src.agent4.service import build_default_service, doc_type_options

AGENT = "Educational Content"        # the name in the sidebar; also the key chat_ui uses
LANG_LABELS = {"en": "English", "ar": "العربية (Arabic)"}
SOURCES = ["Curriculum from Agent 3 (current or earlier)", "Upload a course JSON file", "Enter the course manually"]
LEVELS = ["Beginner", "Intermediate", "Advanced", "Not specified"]


@st.cache_resource      # build the graph once; Streamlit re-runs the script on every click
def get_service():
    return build_default_service()


def _lines(text: str) -> list[str]:
    return [x.strip() for x in text.splitlines() if x.strip()]


# ---------------------------------------------------------------- course source
def _agent3_records() -> list[Agent3Record]:
    """Any curriculum Agent 3 has saved (read from its database), newest first. The one generated in this
    browser session is the fallback when the database cannot be read. Used by the form AND the chat."""
    records = list_agent3_history()
    resp = st.session_state.get("resp")                      # stored by app/agent3_page.py
    if not records and resp and getattr(resp, "curriculum", None):
        fw = resp.alignment.framework if resp.alignment and resp.alignment.framework != "none" else None
        records = [Agent3Record(thread_id=resp.thread_id, title=resp.curriculum.title, status=resp.status,
                                saved_at="this session", curriculum=resp.curriculum, level="Not specified",
                                industry=None, country=None, framework=fw)]
    return records


def _course_from_agent3() -> CourseInfo | None:
    records = _agent3_records()
    resp = st.session_state.get("resp")
    if not records:
        st.info("No curriculum found from Agent 3. Generate one in **Curriculum Research** first, "
                "or use another option.")
        return None
    by_id = {r.thread_id: r for r in records}
    current = getattr(resp, "thread_id", None)
    default = current if current in by_id else records[0].thread_id      # this session's curriculum first
    chosen = by_id[st.selectbox("Which Agent 3 curriculum?", list(by_id), index=list(by_id).index(default),
                                format_func=lambda t: by_id[t].label, key="a4_a3_pick")]
    if chosen.status != "approved":
        st.warning("This curriculum is not approved in Agent 3 yet.")
    level = chosen.level if chosen.level in LEVELS else "Not specified"
    return course_from_agent3(chosen.curriculum, level=level, industry=chosen.industry,
                              country=chosen.country, framework=chosen.framework)


def _course_from_json() -> CourseInfo | None:
    example = CourseInfo(title="Example course", audience="Junior staff", total_hours=4, learning_outcomes=["Outcome 1"],
                         modules=[ModuleInfo(title="Module 1", hours=4, topics=["Topic A"], practical_exercise="Exercise")])
    st.download_button("Download an example file", example.model_dump_json(indent=2), "course_example.json")
    up = st.file_uploader("Course JSON", type=["json"], key="a4_json")
    if not up:
        return None
    try:
        return CourseInfo.model_validate_json(up.getvalue())
    except ValidationError as exc:
        st.error("This file is not a valid course: " + "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:4]))
        return None


def _course_manual() -> CourseInfo | None:
    c1, c2 = st.columns(2)
    title = c1.text_input("Course title", key="a4_m_title")
    audience = c2.text_input("Course audience", key="a4_m_aud")
    level = c1.selectbox("Skill level", LEVELS, key="a4_m_level")
    capstone = c2.text_input("Capstone project (optional)", key="a4_m_cap")
    objectives = st.text_area("Objectives (one per line)", key="a4_m_obj")
    outcomes = st.text_area("Learning outcomes (one per line)", key="a4_m_out")
    st.caption("Modules: add one row per module. Topics are separated by semicolons.")
    rows = st.data_editor(
        [{"Module": "", "Hours": 1, "Topics": "", "Practical exercise": ""}], num_rows="dynamic", key="a4_m_mod",
        use_container_width=True, column_config={"Hours": st.column_config.NumberColumn(min_value=0, step=1)})
    assessments = st.text_area("Assessments (one per line, optional)", key="a4_m_ass")
    prereq = st.text_area("Prerequisites (one per line, optional)", key="a4_m_pre")
    modules = [ModuleInfo(title=str(r["Module"]).strip(), hours=int(r["Hours"] or 0),
                          topics=[t.strip() for t in str(r["Topics"] or "").split(";") if t.strip()],
                          practical_exercise=str(r["Practical exercise"] or "")) for r in rows if str(r["Module"]).strip()]
    try:
        return CourseInfo(title=title, audience=audience, level=level, total_hours=sum(m.hours for m in modules) or 1,
                          objectives=_lines(objectives), prerequisites=_lines(prereq), learning_outcomes=_lines(outcomes),
                          modules=modules, assessments=_lines(assessments), capstone=capstone)
    except ValidationError as exc:
        e = exc.errors()[0]
        st.caption(f"Not ready yet: {'.'.join(map(str, e['loc'])) or 'course'}: {e['msg']}")
        return None


# ---------------------------------------------------------------- request form
def request_form(service) -> None:
    options = doc_type_options()
    keys = [k for k, _, _ in options]
    names = {k: f"{n['en']} / {n['ar']}" + ("" if mvp else "  (beta)") for k, n, mvp in options}
    c1, c2 = st.columns(2)
    doc_type = c1.selectbox("1. Which document type do you need?", keys, format_func=names.get, key="a4_type")
    audience = c2.text_input("3. Who is the intended audience of the document?", key="a4_audience",
                             placeholder="e.g. Prospective participants")
    st.markdown("**2. Which course or curriculum should be used?**")
    source = st.radio("Source", SOURCES, horizontal=True, label_visibility="collapsed", key="a4_source")
    course = {SOURCES[0]: _course_from_agent3, SOURCES[1]: _course_from_json, SOURCES[2]: _course_manual}[source]()
    c3, c4, c5 = st.columns(3)
    language = c3.selectbox("4. Language", list(LANG_LABELS), format_func=LANG_LABELS.get, key="a4_lang")
    c4.selectbox("Output format", ["PDF"], key="a4_fmt")
    template = c5.selectbox("5. Approved template", config.TEMPLATES, key="a4_tpl")
    extra = st.text_area("Additional instructions (optional)", key="a4_extra", max_chars=1000)
    if st.button("Generate document", type="primary", disabled=course is None):
        try:
            request = DocRequest(doc_type=doc_type, audience=audience, language=language, template_id=template,
                                 extra_instructions=extra.strip() or None)
        except ValidationError as exc:
            st.error(f"Please check the request: {exc.errors()[0]['loc'][0]} - {exc.errors()[0]['msg']}")
            return
        with st.spinner("Writing the document section by section (about a minute or more on Groq's free tier)..."):
            _set(service.start(course, request))
        st.rerun()


# ---------------------------------------------------------------- review screen
def _set(resp) -> None:
    st.session_state["a4_resp"] = resp
    st.session_state["a4_ver"] = st.session_state.get("a4_ver", 0) + 1   # fresh widget keys = fresh text boxes


def _key(resp, i: int, kind: str = "txt") -> str:
    return f"a4_{kind}_{resp.thread_id}_{st.session_state.get('a4_ver', 0)}_{i}"


def _edited(resp) -> Document:
    sections = [s.model_copy(update={"body": st.session_state.get(_key(resp, i), s.body)}) if s.origin != "code" else s
                for i, s in enumerate(resp.document.sections)]
    return resp.document.model_copy(update={"sections": sections})


def review_screen(service, resp) -> None:
    doc = resp.document
    if resp.status == "failed":
        st.error("The document could not be generated.")
        st.write(resp.errors)
        if doc is None:
            return
    st.subheader(doc.title)
    if resp.errors and resp.status == "in_review":
        st.error("This document cannot be approved yet. Fix these points (edit the text or regenerate the section):")
        st.write(resp.errors)
    editable = resp.status == "in_review"
    for i, sec in enumerate(doc.sections):
        st.markdown(f"#### {sec.heading}")
        if sec.origin == "code" or not editable:
            st.markdown(sec.body)
            if sec.origin == "code":
                st.caption("Built directly from the course data, so it is not editable.")
            continue
        st.text_area(sec.heading, sec.body, key=_key(resp, i), height=220, label_visibility="collapsed")
        for w in sec.warnings:
            st.warning(w)
        st.checkbox("Regenerate this section", key=_key(resp, i, "rg"))
    if editable:
        feedback = st.text_area("Feedback for regeneration (optional if you selected sections)", key=_key(resp, 0, "fb"))
        c1, c2, c3 = st.columns(3)
        if c1.button("Approve and create the PDF", type="primary"):
            with st.spinner("Checking and exporting..."):
                _set(service.review(resp.thread_id, _edited(resp), approve=True))
            st.rerun()
        if c2.button("Regenerate"):
            chosen = [i for i in range(len(doc.sections)) if st.session_state.get(_key(resp, i, "rg"))]
            try:
                with st.spinner("Rewriting..."):
                    _set(service.review(resp.thread_id, _edited(resp), approve=False, feedback=feedback,
                                        sections=chosen or None))
                st.rerun()
            except ValueError as exc:
                st.warning(str(exc))
        if c3.button("Preview draft PDF"):
            path = service.preview_pdf(resp.thread_id, _edited(resp))
            st.download_button("Download draft PDF", Path(path).read_bytes(), file_name=Path(path).name)
    elif resp.status == "approved" and resp.pdf_path:
        st.success("Approved.")
        st.download_button("Download the PDF", Path(resp.pdf_path).read_bytes(), file_name=Path(resp.pdf_path).name)
        with st.expander("Send by email (optional)"):
            to = st.text_input("Recipients (comma separated)", key="a4_to")
            note = st.text_area("Message (optional)", key="a4_note")
            if st.button("Send"):
                try:
                    sent = service.email_approved(resp.thread_id, to, note)
                    st.success("Sent to: " + ", ".join(sent))
                except (ValueError, RuntimeError, OSError) as exc:
                    st.error(f"Could not send: {exc}")


def _flow():
    """Builds the chat questions with the Agent 3 curricula that exist right now."""
    return build_intake(_agent3_records())


def _new_document() -> None:
    """Button callback: back to the request screen. In chat mode also start a clean conversation."""
    st.session_state["a4_resp"] = None
    if chat_ui.is_active(AGENT):
        chat_ui.begin(AGENT, _flow)


def _chat(service) -> None:
    if chat_ui.ready(AGENT):
        course, request = chat_ui.take_result(AGENT)
        with st.spinner("Writing the document section by section (about a minute or more on Groq's free tier)..."):
            _set(service.start(course, request))
        st.rerun()
    chat_ui.render_chat(AGENT)
    sess = chat_ui.session(AGENT)
    current = sess.intake.current(sess.state) if sess else None
    if current is not None and current.key == "course_json":
        st.download_button("Download an example course file", example_json(), "course_example.json")


def render() -> None:
    st.subheader("Educational Content & Document Generation")
    service = get_service()
    mode = chat_ui.mode_gate(AGENT, _flow)               # Form / Chat buttons
    if mode is None:
        return
    resp = st.session_state.get("a4_resp")
    if resp is None:
        request_form(service) if mode == chat_ui.FORM else _chat(service)
    else:
        st.button("← New document", on_click=_new_document)
        review_screen(service, resp)