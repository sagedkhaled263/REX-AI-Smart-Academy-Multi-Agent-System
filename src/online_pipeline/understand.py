"""Online step: read the conversation and decide what to search for.

The model returns a standalone English search query and the filters the lead clearly stated.
Its output is checked here, so a wrong or invented value never reaches the vector store.
"""
import json
import re

SKILL_LEVELS = {"Beginner", "Intermediate", "Advanced"}
LANGUAGES = {"English", "Arabic"}
HISTORY_TURNS = 6

SYSTEM = """You prepare a search for the course assistant of Andalusia Academy. Read the conversation and return JSON only, with two keys:
- "search_query": a short, standalone English search query for the course catalogue that captures what the lead wants now. Resolve words like "it" or "that course" using earlier messages. If the latest message asks about something new, such as how to contact the academy, make the query about that new thing only. Translate Arabic into English.
- "constraints": an object holding only the keys the lead has clearly stated:
    "skill_level": "Beginner" or "Intermediate" or "Advanced"
    "max_price_egp": a number, the most the lead can pay in Egyptian pounds
    "max_duration_hours": a number
    "language": "English" or "Arabic", the language the lead wants to be taught in (not the language they write in)
    "department": exactly one of: {departments}
    "course_id": like "AA-005", only when the lead refers to one specific course
Do not guess. Leave out any key the lead did not state."""


def clean_constraints(raw, departments: list[str]) -> dict:
    """Keep only valid values; anything else is dropped."""
    if not isinstance(raw, dict):
        return {}
    clean = {}
    level = str(raw.get("skill_level", "")).strip().capitalize()
    if level in SKILL_LEVELS:
        clean["skill_level"] = level
    for key in ("max_price_egp", "max_duration_hours"):
        try:
            value = float(raw[key])
        except (KeyError, TypeError, ValueError):
            continue
        if value > 0:
            clean[key] = int(value) if value == int(value) else value
    language = str(raw.get("language", "")).strip().capitalize()
    if language in LANGUAGES:
        clean["language"] = language
    by_lower = {d.lower(): d for d in departments}
    department = by_lower.get(str(raw.get("department", "")).strip().lower())
    if department:
        clean["department"] = department
    course_id = str(raw.get("course_id", "")).strip().upper()
    if re.fullmatch(r"AA-\d{3}", course_id):
        clean["course_id"] = course_id
    return clean


def understand(history: list[dict], llm, departments: list[str]) -> dict:
    """Return {"search_query": str, "constraints": dict} for the latest lead message."""
    last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    turns = history[-HISTORY_TURNS:]
    conversation = "\n".join(f"{'Lead' if m['role'] == 'user' else 'Assistant'}: {m['content']}" for m in turns)
    messages = [
        {"role": "system", "content": SYSTEM.replace("{departments}", json.dumps(departments, ensure_ascii=False))},
        {"role": "user", "content": f"Conversation:\n{conversation}\n\nReturn the JSON now."},
    ]
    try:
        data = json.loads(llm(messages, json_mode=True, temperature=0.0, max_tokens=600))
        query = str(data.get("search_query", "")).strip() or last_user
        constraints = clean_constraints(data.get("constraints"), departments)
    except (ValueError, AttributeError):
        query, constraints = last_user, {}
    return {"search_query": query, "constraints": constraints}
