"""Online step 1: find the chunks that answer the lead's message.

Run the demo from the repo root:  python -m src.agent1.online_pipeline.retrieval

1. Search the vector store for the chunks closest to the question, limited by the lead's filters.
2. Keep the best few courses among the chunks found.
3. For each kept course, add its overview, audience and price/schedule chunks, so the answer
   always has the basics: what the course is, who it is for, its price, duration and schedule.
   If any modules chunk matched, add all of that course's modules chunks: a module list that is
   split over several chunks is always given whole, never in part.

`constraints` is a plain dict, for example:
  {"skill_level": "Beginner", "max_price_egp": 5000, "language": "Arabic"}
"""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import chromadb

# The index is built by the offline side; the online side only reads it.
from ..offline_indexing.store import COLLECTION, STORE_DIR

POOL = 24                  # how many chunks to search
N_COURSES = 3              # how many courses to answer with
EXTRA_CHUNKS = 2           # matched chunks added per course beyond the basics
HIDDEN_MAX = 5             # courses named as "hidden by the lead's own limits" (one line each, ~30 tokens)
CANDIDATES = 6             # courses handed to the relevance check (it keeps the ones that really fit, at most N_COURSES)
KEY_SECTIONS = ["overview", "audience_prereq", "price_schedule"]

# constraint name -> builder of the Chroma filter clause. Every field used here is filled in for all courses.
CONSTRAINTS = {
    "skill_level": lambda v: {"skill_level": v},
    "max_price_egp": lambda v: {"price_egp": {"$lte": v}},
    "max_duration_hours": lambda v: {"duration_hours": {"$lte": v}},
    "department": lambda v: {"department": v},
    "language": lambda v: {f"language_{v.lower()}": True},
    "course_id": lambda v: {"course_id": v},
    "exclude_course_ids": lambda v: {"course_id": {"$nin": list(v)}},   # "any other courses": leave out the ones already shown
}


@dataclass
class Retrieval:
    hits: list[dict]                                 # chunks to answer from, grouped by course
    applied: dict = field(default_factory=dict)      # filters used in the search
    courses: list[str] = field(default_factory=list)  # course ids kept, best first
    total_courses: int = 0                           # how many courses the academy has (hits show only a few)
    dropped: int = 0                                 # candidates the relevance check judged unrelated to the question
    note: str = ""                                   # facts the reply must state, e.g. what the lead's limits hid
    catalogue: str = ""                              # one line per course; only when the lead asks for the full list


def _collection(store_dir: Path):
    return chromadb.PersistentClient(path=str(store_dir)).get_collection(COLLECTION, embedding_function=None)


def search(query: str, embed, n_results: int = 5, where: dict | None = None, store_dir: Path = STORE_DIR) -> list[dict]:
    """Return the closest chunks to `query`, optionally limited by a metadata filter.

    `where` uses Chroma filter syntax, e.g. {"$and": [{"skill_level": "Beginner"}, {"price_egp": {"$lte": 5000}}]}.
    A smaller distance means a closer match.
    """
    result = _collection(store_dir).query(
        query_embeddings=embed([query], is_query=True),
        n_results=n_results,
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    return [
        {"chunk_id": cid, "text": text, "metadata": meta, "distance": dist}
        for cid, text, meta, dist in zip(
            result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
        )
    ]


def course_sections(course_id: str, sections: list[str], store_dir: Path = STORE_DIR) -> list[dict]:
    """Fetch chosen sections of one course directly, with no search."""
    result = _collection(store_dir).get(
        where={"$and": [{"course_id": course_id}, {"section": {"$in": sections}}]},
        include=["documents", "metadatas"],
    )
    chunks = [
        {"chunk_id": cid, "text": text, "metadata": meta, "distance": None}
        for cid, text, meta in zip(result["ids"], result["documents"], result["metadatas"])
    ]
    return sorted(chunks, key=lambda c: (sections.index(c["metadata"]["section"]), c["chunk_id"]))


def known_values(field_name: str, store_dir: Path = STORE_DIR) -> list[str]:
    """Distinct values of a metadata field in the store, e.g. the real department names."""
    metadatas = _collection(store_dir).get(include=["metadatas"])["metadatas"]
    return sorted({m[field_name] for m in metadatas if field_name in m})


@lru_cache(maxsize=4)
def _catalogue(store_dir: str) -> tuple:
    metadatas = _collection(Path(store_dir)).get(include=["metadatas"])["metadatas"]
    by_id: dict = {}
    for m in metadatas:
        if m.get("doc_type") == "course":
            by_id.setdefault(m["course_id"], m)
    return tuple(by_id[k] for k in sorted(by_id))


def catalogue(store_dir: Path = STORE_DIR) -> list[dict]:
    """One metadata record per course (the store never changes while the app runs, so this is cached)."""
    return list(_catalogue(str(store_dir)))


def format_catalogue(courses: list[dict]) -> str:
    return "\n".join(
        f"{c['course_id']} | {c.get('title_en')} | {c.get('department')} | {c.get('skill_level')} | "
        f"{c.get('duration_hours')} h | {c.get('price_egp')} EGP | {c.get('delivery_mode') or 'format not stated'}"
        for c in courses)


def why_excluded(course: dict, applied: dict) -> list[str]:
    """Which of the lead's limits this course does not meet (empty when it meets all of them)."""
    reasons = []
    if "skill_level" in applied and course.get("skill_level") != applied["skill_level"]:
        reasons.append(f"level is {course.get('skill_level')}, not {applied['skill_level']}")
    price, hours = course.get("price_egp"), course.get("duration_hours")
    if "max_price_egp" in applied and price is not None and price > applied["max_price_egp"]:
        reasons.append(f"costs {price} EGP, over the budget of {applied['max_price_egp']} EGP")
    if "max_duration_hours" in applied and hours is not None and hours > applied["max_duration_hours"]:
        reasons.append(f"takes {hours} hours, over the {applied['max_duration_hours']} hours available")
    return reasons


def limits_summary(courses: list[dict], applied: dict, shown: list[str]) -> str:
    """The courses that meet the lead's budget / level / hours but are not in CONTEXT, WITH their details.
    A note that only gave a count made the model invent the courses when the lead asked to list them."""
    limits = {k: v for k, v in applied.items() if k != "exclude_course_ids"}        # "other courses" does not change the limits
    if not limits or not set(limits) <= {"skill_level", "max_price_egp", "max_duration_hours"}:
        return ""                       # topic filters (department, language) cannot be counted from these three rules
    fit = [c for c in courses if not why_excluded(c, limits)]
    if not fit or all(c["course_id"] in shown for c in fit):
        return ""
    return (f"{len(fit)} of the academy's courses meet the lead's budget, level and hours; {len(shown)} of them are in CONTEXT. "
            "ALL of them are listed here, and these are the ONLY details you may give about them (never invent a course, title, "
            "number of hours or price). If the lead asks to list the courses that fit, use this list. Say honestly if one is "
            "not about the lead's topic:\n" + format_catalogue(fit[:12]))


def hidden_by_limits(query: str, embed, applied: dict, kept: list[str], store_dir: Path = STORE_DIR) -> str:
    """The closest courses to the question that the lead's own limits (budget, level, hours) kept out of the results.
    Without this the assistant sees only what passed the filters and wrongly says a topic is not offered."""
    if not applied:
        return ""
    found = search(query, embed, n_results=POOL, store_dir=store_dir)
    ranked: list[str] = []
    for hit in found:
        if hit["metadata"]["course_id"] not in ranked:
            ranked.append(hit["metadata"]["course_id"])
    by_id = {c["course_id"]: c for c in catalogue(store_dir)}
    lines = []
    for course_id in ranked[:HIDDEN_MAX]:
        reasons = why_excluded(by_id.get(course_id, {}), applied) if course_id not in kept else []
        if reasons:
            c = by_id[course_id]
            lines.append(f"- {course_id} {c.get('title_en')} ({'; '.join(reasons)})")
    if not lines:
        return ""
    return ("These courses are among the closest matches to the question but the lead's own limits kept them out of the results. "
            "Mention them and say which limit they exceed; never say the topic is missing:\n" + "\n".join(lines))


def to_where(constraints: dict) -> dict | None:
    """Combine constraints into one Chroma `where` filter (None when there are none)."""
    clauses = [CONSTRAINTS[name](value) for name, value in constraints.items()]
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


def retrieve(query: str, embed, constraints: dict | None = None, store_dir: Path = STORE_DIR, select=None) -> Retrieval:
    """Find the best courses for the question and return the chunks to answer from.
    `select(ids, blurbs) -> ids | None` (optional) judges which candidates are really related to the question (relevance.py)."""
    applied = {name: value for name, value in (constraints or {}).items() if name in CONSTRAINTS}
    found = search(query, embed, n_results=POOL, where=to_where(applied), store_dir=store_dir)

    ranked = []  # course ids, best matching chunk first
    for hit in found:
        if hit["metadata"]["course_id"] not in ranked:
            ranked.append(hit["metadata"]["course_id"])
    single = "course_id" in applied  # the lead named one course: answer about it in more depth
    related = ranked
    if select is not None and not single and ranked:
        blurbs: dict[str, str] = {}               # what each course teaches: its overview and learning outcomes, not the price chunk
        for cid in ranked[:CANDIDATES]:
            parts = course_sections(cid, ["overview", "outcomes"], store_dir)
            blurbs[cid] = " ".join(c["text"].split("\n", 1)[-1] for c in parts)
        judged = select(ranked[:CANDIDATES], blurbs)
        if judged is not None:                    # None = the check could not run: keep everything, as before
            related = [c for c in judged if c in ranked]
    dropped = len(ranked[:CANDIDATES]) - len(related) if related is not ranked else 0
    courses = related[: 1 if single else N_COURSES]
    extras_per_course = 4 if single else EXTRA_CHUNKS

    hits = []
    for course_id in courses:
        mine = [h for h in found if h["metadata"]["course_id"] == course_id]
        sections = KEY_SECTIONS + (["modules"] if any(h["metadata"]["section"] == "modules" for h in mine) else [])
        basics = course_sections(course_id, sections, store_dir)
        taken = {c["chunk_id"] for c in basics}
        matched = [h for h in mine if h["chunk_id"] not in taken]
        hits += basics + matched[:extras_per_course]
    return Retrieval(hits=hits, applied=applied, courses=courses, dropped=dropped)


if __name__ == "__main__":
    from ..offline_indexing.embed import hash_embedder
    from ..offline_indexing.store import TEST_STORE_DIR

    embed = hash_embedder()
    cases = {
        "no filters": ("course for me", {}),
        "level and budget": ("course for me", {"skill_level": "Beginner", "max_price_egp": 5000}),
        "nothing fits": ("course for me", {"skill_level": "Intermediate", "max_price_egp": 3000}),
        "one named course": ("what will I learn", {"course_id": "AA-005"}),
    }
    for title, (query, constraints) in cases.items():
        r = retrieve(query, embed, constraints, store_dir=TEST_STORE_DIR)
        print(f"\n{title}\n  filters : {r.applied}\n  courses : {r.courses}\n  chunks  : {[h['chunk_id'] for h in r.hits]}")
