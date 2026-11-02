"""Course source for Agent 5: the approved curricula that Agent 3 has saved.

Agent 5 never lets the user type course details. It reads them from Agent 3 (the spec: 'connect with the
Curriculum Agent to ensure accurate course information'), copies the facts into `CourseFacts`, and only
those facts may appear in the marketing copy. Only APPROVED curricula are offered.

Reading Agent 3's database is done by Agent 4's tested `list_agent3_history`. It is injected (`list_fn`),
so tests need no database."""
from __future__ import annotations

from typing import Any, Callable

from .schemas import CourseFacts


class CourseError(ValueError):
    """A course cannot be used. The message is written for the user."""


ListFn = Callable[[], list[Any]]     # returns Agent3Record-like objects, newest first


def _default_list() -> list[Any]:
    from src.agent4.history import list_agent3_history     # lazy: only needed when the real database is read
    return list_agent3_history()


def facts_from_record(record: Any) -> CourseFacts:
    """Copy the facts out of one saved curriculum. Raises CourseError if it cannot be promoted."""
    cur = record.curriculum
    hours = sum(m.hours for m in cur.modules)
    if hours <= 0:
        raise CourseError(f"'{cur.title}' has no training hours, so it cannot be promoted.")
    return CourseFacts(
        course_id=record.thread_id, title=cur.title, audience=cur.target_audience, level=record.level,
        total_hours=hours, outcomes=list(cur.learning_outcomes), module_titles=[m.title for m in cur.modules],
        capstone=cur.capstone_project, framework=record.framework, approved=record.status == "approved")


def _approved_records(list_fn: ListFn | None) -> list[Any]:
    return [r for r in (list_fn or _default_list)() if r.status == "approved"]


def approved_courses(list_fn: ListFn | None = None) -> list[CourseFacts]:
    """Every approved curriculum, newest first. Unusable ones (no hours) are left out, not errors."""
    courses = []
    for record in _approved_records(list_fn):
        try:
            courses.append(facts_from_record(record))
        except CourseError:
            continue
    return courses


def course_options(list_fn: ListFn | None = None) -> list[tuple[str, str]]:
    """(course_id, label) for the form's picker and the chat's numbered list."""
    options = []
    for record in _approved_records(list_fn):
        try:
            facts_from_record(record)
        except CourseError:
            continue
        options.append((record.thread_id, f"{record.curriculum.title} | {record.level} | {record.saved_at[:10]}"))
    return options


def get_course(course_id: str, list_fn: ListFn | None = None) -> CourseFacts:
    """The facts for one course, or a CourseError saying why it cannot be used."""
    for record in (list_fn or _default_list)():
        if record.thread_id == course_id:
            if record.status != "approved":
                raise CourseError(f"'{record.curriculum.title}' is not approved in Agent 3 yet. "
                                  "Approve it there first.")
            return facts_from_record(record)
    raise CourseError("That course was not found. Generate and approve it in Curriculum Research first.")