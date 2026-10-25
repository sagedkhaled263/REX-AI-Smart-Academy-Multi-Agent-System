"""Step 4 of the offline pipeline: attach metadata to every chunk.

Metadata is used later to filter retrieval (level, department, price, language)
and to trace every answer back to its source file and document.
Missing values stay None; nothing is guessed.
"""
from .chunk import build_chunks
from .clean import clean_all

# Which data files each course chunk section is built from.
SECTION_SOURCES = {
    "overview": ["courses.json"],
    "outcomes": ["courses.json"],
    "modules": ["courses.json"],
    "audience_prereq": ["courses.json"],
    "careers_tools": ["courses.json"],
    "price_schedule": ["pricing_promotions.json", "schedules.csv"],
    "instructors": ["instructors.json", "courses.json"],
}

METADATA_KEYS = [
    "doc_type", "course_id", "section", "title_en", "department", "skill_level",
    "target_audience", "duration_hours", "language", "format", "delivery_mode",
    "prerequisites", "price_egp", "accreditation",
    "source_file", "source_doc", "data_update_date",
]


def _pdf_names(meta: dict) -> dict[str, str]:
    """Map the course `source_doc` codes to the real PDF file names listed in the data's meta."""
    names = {}
    for name in meta.get("sources", []):
        if "Courses" in name:
            names["courses_pdf"] = name
        elif "Portfolio" in name:
            names["portfolio_pdf"] = name
    return names


def _course_metadata(chunk: dict, course: dict, meta: dict, pdfs: dict) -> dict:
    return {
        "doc_type": "course",
        "course_id": course["course_id"],
        "section": chunk["section"],
        "title_en": course["title_en"],
        "department": course.get("department"),
        "skill_level": course.get("skill_level"),
        "target_audience": course.get("target_audience"),
        "duration_hours": course.get("duration_hours"),
        "language": course.get("languages") or None,
        "format": course.get("format"),
        "delivery_mode": course.get("delivery_mode"),
        "prerequisites": course.get("prerequisites") or None,
        "price_egp": course.get("price_egp"),
        "accreditation": course.get("accreditation") or None,
        "source_file": SECTION_SOURCES[chunk["section"]],
        "source_doc": pdfs.get(course.get("source_doc"), course.get("source_doc")),
        "data_update_date": meta["update_date"],
    }


def attach_metadata(chunks: list[dict], cleaned: dict) -> list[dict]:
    """Return [{"chunk_id", "text", "metadata": {...}}, ...] with every METADATA_KEYS key present."""
    courses = {c["course_id"]: c for c in cleaned["courses"]}
    meta = cleaned["meta"]
    pdfs = _pdf_names(meta)
    out = []
    for ch in chunks:
        md = _course_metadata(ch, courses[ch["course_id"]], meta, pdfs)
        out.append({"chunk_id": ch["chunk_id"], "text": ch["text"], "metadata": md})
    return out


def build_records(data_dir=None, as_of=None) -> list[dict]:
    """Clean, chunk and attach metadata in one call."""
    cleaned = clean_all(**({"data_dir": data_dir} if data_dir else {}), as_of=as_of)
    return attach_metadata(build_chunks(cleaned), cleaned)


if __name__ == "__main__":
    import json
    records = build_records()
    missing = [r["chunk_id"] for r in records if set(r["metadata"]) != set(METADATA_KEYS)]
    print("records:", len(records), "| records with wrong metadata keys:", missing or "none")
    for cid in ("AA-005::price_schedule", "AA-001::overview"):
        r = next(r for r in records if r["chunk_id"] == cid)
        print(f"\n--- {cid} ---")
        print(json.dumps(r["metadata"], ensure_ascii=False, indent=2))
