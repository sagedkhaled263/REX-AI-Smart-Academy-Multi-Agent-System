"""Step 3 of the offline pipeline: split the cleaned data into self-contained text chunks.

Each course becomes several chunks, one per topic.
Every chunk starts with the course title and id so it makes sense on its own.
Metadata beyond the basics (chunk_id, doc_type, course_id, section) is added in the next step.
"""
from .clean import clean_all

MODULE_CHUNK_MAX_CHARS = 1000
NOT_STATED = "not stated in the academy documents"


def _line(label: str, value) -> str | None:
    """'Label: value' for a non-empty value; lists are joined with commas."""
    if value in (None, "", []):
        return None
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    return f"{label}: {value}"


def _chunk(course: dict, section: str, lines: list, part: int | None = None) -> dict:
    """Build one chunk with a title header; drops empty lines."""
    header = f"Course: {course['title_en']} ({course['course_id']})"
    body = "\n".join(l for l in lines if l)
    suffix = f"::{part}" if part else ""
    return {
        "chunk_id": f"{course['course_id']}::{section}{suffix}",
        "doc_type": "course",
        "course_id": course["course_id"],
        "section": section,
        "text": f"{header}\n{body}",
    }


def _bullets(label: str, items: list[str]) -> list[str]:
    return [f"{label}:"] + [f"- {i}" for i in items] if items else []


def overview_chunk(c: dict) -> dict:
    return _chunk(c, "overview", [
        _line("Summary", c.get("summary")),
        _line("Department", c.get("department")),
        _line("Skill level", c.get("skill_level")),
        _line("Duration", f"{c['duration_hours']} hours" if c.get("duration_hours") else None),
        _line("Duration note", c.get("duration_note")),
        _line("Format", c.get("format")),
        _line("Venue", c.get("venue")),
        _line("Language", c.get("languages")),
        _line("Accreditation", c.get("accreditation")),
    ])


def outcomes_chunk(c: dict) -> dict | None:
    if not c.get("learning_outcomes"):
        return None
    return _chunk(c, "outcomes", _bullets("Learning outcomes", c["learning_outcomes"]))


def module_chunks(c: dict) -> list[dict]:
    """Group consecutive modules into chunks of at most MODULE_CHUNK_MAX_CHARS."""
    blocks = []
    for m in c.get("modules") or []:
        blocks.append("\n".join([m["title"]] + [f"- {t}" for t in m.get("topics") or []]))
    groups, current = [], []
    for block in blocks:
        if current and len("\n".join(current + [block])) > MODULE_CHUNK_MAX_CHARS:
            groups.append(current)
            current = []
        current.append(block)
    if current:
        groups.append(current)
    return [_chunk(c, "modules", ["Modules:"] + g, part=i) for i, g in enumerate(groups, 1)]


def audience_chunk(c: dict) -> dict:
    return _chunk(c, "audience_prereq", [
        _line("Target audience", c.get("target_audience") or NOT_STATED),
        _line("Prerequisites", c.get("prerequisites") or NOT_STATED),
    ])


def careers_tools_chunk(c: dict) -> dict | None:
    lines = [
        *_bullets("Career outcomes", c.get("career_outcomes")),
        _line("Tools", c.get("tools")),
        *_bullets("Practical components", c.get("practical_components")),
        *_bullets("Deliverables", c.get("deliverables")),
    ]
    return _chunk(c, "careers_tools", lines) if any(lines) else None


def price_schedule_chunk(c: dict, as_of: str) -> dict:
    price = f"{c['price_egp']} EGP" if c.get("price_egp") is not None else NOT_STATED
    lines = [f"Price: {price}", "Discounts, promotions and installments: not stated in the academy documents"]
    if c["schedules"]:
        for s in c["schedules"]:
            note = f" ({s['notes']})" if s["notes"] else ""
            lines.append(f"Schedule: {s['date_text']}{note}, status as of {as_of}: {s['status']}")
    else:
        lines.append(f"Schedule: {NOT_STATED}")
    return _chunk(c, "price_schedule", lines)


def instructor_chunk(c: dict) -> dict:
    if c["instructors"]:
        lines = []
        for i in c["instructors"]:
            lines.append(f"Instructor: {i['name']}" + (f", {i['title']}" if i.get("title") else ""))
            lines.append(_line("Bio", i.get("bio")))
    else:
        lines = [f"Instructors: {c['instructor_note'] or NOT_STATED}"]
    return _chunk(c, "instructors", lines)


def course_chunks(c: dict, as_of: str) -> list[dict]:
    chunks = [
        overview_chunk(c),
        outcomes_chunk(c),
        *module_chunks(c),
        audience_chunk(c),
        careers_tools_chunk(c),
        price_schedule_chunk(c, as_of),
        instructor_chunk(c),
    ]
    return [ch for ch in chunks if ch]


def build_chunks(cleaned: dict) -> list[dict]:
    """All chunks for the cleaned data."""
    as_of = cleaned["meta"]["as_of"]
    return [ch for c in cleaned["courses"] for ch in course_chunks(c, as_of)]


if __name__ == "__main__":
    from collections import Counter
    chunks = build_chunks(clean_all())
    sizes = [len(c["text"]) for c in chunks]
    print("total chunks:", len(chunks), "| unique ids:", len({c["chunk_id"] for c in chunks}))
    print("by section  :", dict(Counter(c["section"] for c in chunks)))
    print("chars       : min", min(sizes), "| avg", sum(sizes) // len(sizes), "| max", max(sizes))
    for cid in ("AA-005::price_schedule", "AA-005::instructors"):
        ch = next(c for c in chunks if c["chunk_id"] == cid)
        print(f"\n--- {cid} ---\n{ch['text']}")
