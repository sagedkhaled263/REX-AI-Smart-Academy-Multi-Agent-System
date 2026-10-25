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
from pathlib import Path

import chromadb

# The index is built by the offline side; the online side only reads it.
from ..offline_indexing.store import COLLECTION, STORE_DIR

POOL = 24                  # how many chunks to search
N_COURSES = 3              # how many courses to answer with
EXTRA_CHUNKS = 2           # matched chunks added per course beyond the basics
KEY_SECTIONS = ["overview", "audience_prereq", "price_schedule"]

# constraint name -> builder of the Chroma filter clause. Every field used here is filled in for all courses.
CONSTRAINTS = {
    "skill_level": lambda v: {"skill_level": v},
    "max_price_egp": lambda v: {"price_egp": {"$lte": v}},
    "max_duration_hours": lambda v: {"duration_hours": {"$lte": v}},
    "department": lambda v: {"department": v},
    "language": lambda v: {f"language_{v.lower()}": True},
    "course_id": lambda v: {"course_id": v},
}


@dataclass
class Retrieval:
    hits: list[dict]                                 # chunks to answer from, grouped by course
    applied: dict = field(default_factory=dict)      # filters used in the search
    courses: list[str] = field(default_factory=list)  # course ids kept, best first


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


def to_where(constraints: dict) -> dict | None:
    """Combine constraints into one Chroma `where` filter (None when there are none)."""
    clauses = [CONSTRAINTS[name](value) for name, value in constraints.items()]
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


def retrieve(query: str, embed, constraints: dict | None = None, store_dir: Path = STORE_DIR) -> Retrieval:
    """Find the best courses for the question and return the chunks to answer from."""
    applied = {name: value for name, value in (constraints or {}).items() if name in CONSTRAINTS}
    found = search(query, embed, n_results=POOL, where=to_where(applied), store_dir=store_dir)

    ranked = []  # course ids, best matching chunk first
    for hit in found:
        if hit["metadata"]["course_id"] not in ranked:
            ranked.append(hit["metadata"]["course_id"])
    single = "course_id" in applied  # the lead named one course: answer about it in more depth
    courses = ranked[: 1 if single else N_COURSES]
    extras_per_course = 4 if single else EXTRA_CHUNKS

    hits = []
    for course_id in courses:
        mine = [h for h in found if h["metadata"]["course_id"] == course_id]
        sections = KEY_SECTIONS + (["modules"] if any(h["metadata"]["section"] == "modules" for h in mine) else [])
        basics = course_sections(course_id, sections, store_dir)
        taken = {c["chunk_id"] for c in basics}
        matched = [h for h in mine if h["chunk_id"] not in taken]
        hits += basics + matched[:extras_per_course]
    return Retrieval(hits=hits, applied=applied, courses=courses)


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
