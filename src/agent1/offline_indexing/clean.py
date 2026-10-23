"""Step 2 of the offline pipeline: clean the loaded data and join it per course.

Cleaning only normalises form (casing, whitespace, typos, types). It never
invents a value: anything missing in the source stays None / [] and is
reported in the cleaning report instead.
"""
import re
from datetime import date
from pathlib import Path

from .load import DATA_DIR, load_courses, load_instructors, load_pricing, load_schedules

_INVISIBLE = re.compile("[​‌‍‎‏﻿]")
TYPO_FIXES = {"Bacelor's": "Bachelor's"}
SKILL_LEVELS = {"Beginner", "Intermediate", "Advanced"}
# Fields a lead is likely to ask about; a gap in any of these is reported.
KEY_FIELDS = [
    "target_audience", "prerequisites", "learning_outcomes", "modules",
    "format", "price_egp", "schedules", "instructors",
]
# course notes of the form: Instructors are listed only as 'Andalusia Instructors' (no names).
_GENERIC_INSTRUCTORS = re.compile(r"Instructors are listed only as '(.+?)'")
REPORT_PATH = DATA_DIR / "processed" / "cleaning_report.md"


def clean_text(s: str) -> str:
    """Strip invisible characters, turn nbsp into a space, collapse whitespace, fix known typos."""
    s = _INVISIBLE.sub("", s).replace(" ", " ")
    s = re.sub(r"\s+", " ", s).strip()
    for wrong, right in TYPO_FIXES.items():
        s = s.replace(wrong, right)
    return s


def clean_value(v):
    """Apply clean_text to every string inside nested lists/dicts."""
    if isinstance(v, str):
        return clean_text(v)
    if isinstance(v, list):
        return [clean_value(x) for x in v]
    if isinstance(v, dict):
        return {k: clean_value(x) for k, x in v.items()}
    return v


def clean_skill_level(level: str | None) -> str | None:
    if not level:
        return None
    level = level.strip().capitalize()
    if level not in SKILL_LEVELS:
        raise ValueError(f"Unknown skill level: {level!r}")
    return level


def clean_language(language: str | None) -> list[str]:
    """'English or Arabic' -> ['English', 'Arabic']."""
    if not language:
        return []
    return [p.strip() for p in re.split(r"\s+or\s+|,|/|&|\band\b", language) if p.strip()]


def delivery_mode(fmt: str | None) -> str | None:
    """Reduce the free-text format to Online / Hybrid / None (unknown)."""
    if not fmt:
        return None
    f = fmt.lower()
    if "hybrid" in f:
        return "Hybrid"
    if "online" in f:
        return "Online"
    return None


def schedule_status(start: date | None, end: date | None, as_of: date) -> str:
    """Derive ended / ongoing / upcoming instead of trusting the stored string."""
    if not start or not end:
        return "unknown"
    if end < as_of:
        return "ended"
    if start > as_of:
        return "upcoming"
    return "ongoing"


def _parse_date(s: str) -> date | None:
    return date.fromisoformat(s) if s else None


def clean_schedules(rows: list[dict], as_of: date) -> dict[str, list[dict]]:
    """Group schedule rows by course_id with real dates and a derived status."""
    by_course: dict[str, list[dict]] = {}
    for row in rows:
        start, end = _parse_date(row["start_date"]), _parse_date(row["end_date"])
        by_course.setdefault(row["course_id"], []).append({
            "schedule_id": row["schedule_id"],
            "date_text": clean_text(row["date_text"]),
            "start_date": start,
            "end_date": end,
            "status": schedule_status(start, end, as_of),
            "notes": clean_text(row["notes"]) or None,
        })
    return by_course


def instructor_note(course: dict) -> str | None:
    """Text for courses that name only a group (e.g. 'Andalusia Instructors') instead of people.

    Such a group is not added to the instructors table; it is kept as a plain note.
    """
    if course["instructors"]:
        return None
    for note in course.get("notes") or []:
        match = _GENERIC_INSTRUCTORS.search(note)
        if match:
            return f"Taught by {match.group(1)} (individual names not provided)"
    return None


def clean_all(data_dir: Path = DATA_DIR, as_of: date | None = None) -> dict:
    """Return {"courses": [...], "warnings": [...], "meta": {...}}.

    Each course gets: cleaned fields, `languages` (list), `delivery_mode`,
    `price_egp`, `schedules` (list), `instructors` (list of dicts), `instructor_note`.
    Each warning is {course_id, kind ("gap" or "note"), field, message}.
    """
    as_of = as_of or date.today()
    raw = load_courses(data_dir)
    prices = {p["course_id"]: p["fee"] for p in load_pricing(data_dir)["prices"]}
    instructors = {i["instructor_id"]: i for i in load_instructors(data_dir)["instructors"]}
    schedules = clean_schedules(load_schedules(data_dir), as_of)

    courses, warnings = [], []
    for c in raw["courses"]:
        c = clean_value(c)
        cid = c["course_id"]
        c["skill_level"] = clean_skill_level(c.get("skill_level"))
        c["languages"] = clean_language(c.pop("language", None))
        c["delivery_mode"] = delivery_mode(c.get("format"))
        c["price_egp"] = prices.get(cid)
        c["schedules"] = schedules.get(cid, [])
        c["instructors"] = [
            {k: clean_value(instructors[i].get(k)) for k in ("instructor_id", "name", "title", "bio")}
            for i in (c.get("instructor_ids") or []) if i in instructors
        ]
        c["instructor_note"] = instructor_note(c)
        for field in KEY_FIELDS:
            if c.get(field) in (None, [], ""):
                warnings.append({"course_id": cid, "kind": "gap", "field": field,
                                 "message": "missing in source data"})
        for note in c.get("notes") or []:
            warnings.append({"course_id": cid, "kind": "note", "field": "notes", "message": note})
        courses.append(c)

    for i in instructors.values():
        for note in i.get("notes") or []:
            warnings.append({"course_id": ",".join(i["course_ids"]), "kind": "note",
                             "field": f"instructor {i['name']}", "message": clean_text(note)})

    meta = {**raw["meta"], "as_of": as_of.isoformat()}
    return {"courses": courses, "warnings": warnings, "meta": meta}


def write_report(result: dict, path: Path = REPORT_PATH) -> Path:
    """Write the warnings as a Markdown report for the team."""
    warnings = result["warnings"]
    gaps = [w for w in warnings if w["kind"] == "gap"]
    notes = [w for w in warnings if w["kind"] == "note"]
    lines = [
        "# Cleaning report",
        "",
        f"Source data updated: {result['meta']['update_date']} | cleaned as of: {result['meta']['as_of']}",
        f"Courses: {len(result['courses'])} | "
        f"data gaps: {len(gaps)} | notes from the source: {len(notes)}",
        "",
        "Nothing below was guessed or filled in. Missing values stay empty in the cleaned data.",
        "",
        "## Data gaps (missing in the source files)",
        "",
        "| Course | Missing field |",
        "|---|---|",
    ]
    lines += [f"| {w['course_id']} | {w['field']} |" for w in gaps]
    lines += ["", "## Notes carried over from the source", "", "| Course | Note |", "|---|---|"]
    lines += [f"| {w['course_id']} | {w['message']} |" for w in notes]
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


if __name__ == "__main__":
    result = clean_all()
    print("as_of:", result["meta"]["as_of"], "| courses:", len(result["courses"]))
    c = next(c for c in result["courses"] if c["course_id"] == "AA-005")
    print("AA-005:", {k: c[k] for k in ("skill_level", "languages", "price_egp", "instructors", "instructor_note")})
    c = next(c for c in result["courses"] if c["course_id"] == "AA-008")
    print("AA-008:", {k: c[k] for k in ("skill_level", "price_egp", "schedules")})
    print("report written to:", write_report(result))
