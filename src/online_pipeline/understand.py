"""Online step: read the conversation and decide what to search for.

The model returns a standalone English search query and the filters the lead clearly stated.
Its output is checked here against the values that really exist in the data, so a wrong or
invented value never reaches the vector store.

`options` holds those real values: {"departments": [...], "levels": [...]}.
"""
import json
import re

LANGUAGES = {"English", "Arabic"}
HISTORY_TURNS = 6

SYSTEM = """You prepare a search for the course assistant of Andalusia Academy. Read the conversation and return JSON only, with two keys:
- "search_query": a short, standalone English search query for the course catalogue that captures what the lead wants now. Resolve words like "it" or "that course" using earlier messages. If the latest message asks about something new, such as how to contact the academy, make the query about that new thing only. Translate Arabic into English.
- "constraints": an object holding only the keys the lead has clearly stated:
    "skill_level": exactly one of: {levels}. If the lead's level is higher than all of these (for example an expert), leave skill_level out.
    "max_price_egp": a number, the most the lead can pay in Egyptian pounds
    "max_duration_hours": a number
    "language": "English" or "Arabic", the language the lead wants to be taught in (not the language they write in)
    "department": exactly one of: {departments}
    "course_id": like "AA-005", only when the lead refers to one specific course
Do not guess. Leave out any key the lead did not state."""


def clean_constraints(raw, options: dict) -> dict:
    """Keep only valid values; anything else is dropped."""
    if not isinstance(raw, dict):
        return {}
    clean = {}
    levels = {v.lower(): v for v in options["levels"]}
    level = levels.get(str(raw.get("skill_level", "")).strip().lower())
    if level:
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
    departments = {v.lower(): v for v in options["departments"]}
    department = departments.get(str(raw.get("department", "")).strip().lower())
    if department:
        clean["department"] = department
    course_id = str(raw.get("course_id", "")).strip().upper()
    if re.fullmatch(r"AA-\d{3}", course_id):
        clean["course_id"] = course_id
    return clean


def understand(history: list[dict], llm, options: dict) -> dict:
    """Return {"search_query": str, "constraints": dict} for the latest lead message."""
    last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    turns = history[-HISTORY_TURNS:]
    conversation = "\n".join(f"{'Lead' if m['role'] == 'user' else 'Assistant'}: {m['content']}" for m in turns)
    system = SYSTEM.replace("{levels}", json.dumps(options["levels"], ensure_ascii=False))
    system = system.replace("{departments}", json.dumps(options["departments"], ensure_ascii=False))
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Conversation:\n{conversation}\n\nReturn the JSON now."},
    ]
    try:
        data = json.loads(llm(messages, json_mode=True, temperature=0.0, max_tokens=600))
        query = str(data.get("search_query", "")).strip() or last_user
        constraints = clean_constraints(data.get("constraints"), options)
    except (ValueError, AttributeError):
        query, constraints = last_user, {}
    return {"search_query": query, "constraints": constraints}
