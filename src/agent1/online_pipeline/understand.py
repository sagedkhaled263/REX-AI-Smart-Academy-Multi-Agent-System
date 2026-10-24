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


_FILLER = set("""the a an your you we i me my tell show give list see what which are is do does have has there any all
every available offered offer offering academy andalusia please can could would like to of in here currently now only
these those them full entire complete whole how many for and other others more else anything something
besides""".split())
_NOUNS = {"course", "courses", "catalog", "catalogue"}
_ARABIC_ALL = re.compile(r"(كل|جميع|كافة)\s*(ال)?(كورسات|دورات|الكورسات|الدورات)|(الكورسات|الدورات)\s*(المتاحة|المتوفرة)")


def asks_for_everything(text: str) -> bool:
    """A plain-words check for "what courses do you have" / "list all the courses" / "are these the only ones":
    the question mentions courses and nothing else (no topic, level or price). Backs up the model's judgment."""
    if _ARABIC_ALL.search(text or ""):
        return True
    words = re.findall(r"[a-z']+", (text or "").lower())
    return bool(_NOUNS & set(words)) and not [w for w in words if w not in _FILLER and w not in _NOUNS]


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


def understand(history: list[dict], llm, options: dict, profile=None) -> dict:
    """Return {"search_query": str, "constraints": dict} for the latest lead message.
    `profile` (optional LeadProfile) adds what the lead said in the intake questions."""
    last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    turns = history[-HISTORY_TURNS:]
    conversation = "\n".join(f"{'Lead' if m['role'] == 'user' else 'Assistant'}: {m['content']}" for m in turns)
    system = SYSTEM.replace("{levels}", json.dumps(options["levels"], ensure_ascii=False))
    system = system.replace("{departments}", json.dumps(options["departments"], ensure_ascii=False))
    if profile is not None and profile.prompt_block():
        system += "\n\n" + profile.prompt_block()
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
    list_all = asks_for_everything(last_user)   # decided by the wording check, not the model: it overfired
    return {"search_query": query, "constraints": constraints, "list_all": list_all}
