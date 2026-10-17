"""Online step 1: search the vector store with the lead's constraints, safely.

Run the demo from the repo root:  python -m src.online_pipeline.retrieval

Two rules protect the answer from filters that hide good courses:
  1. Only filter on fields that are filled in for every chunk. A field with gaps is skipped,
     because an empty value would be treated as "does not match".
  2. If the filters leave no results, drop them one at a time (least important first)
     and search again, and report what was dropped so the chatbot can say so.

`constraints` is a plain dict, for example:
  {"skill_level": "Beginner", "max_price_egp": 5000, "language": "Arabic"}
"""
from dataclasses import dataclass, field
from pathlib import Path

import chromadb

# The index is built by the offline side; the online side only reads it.
from ..offline_indexing.store import COLLECTION, STORE_DIR

def search(query: str, embed, n_results: int = 5, where: dict | None = None, store_dir: Path = STORE_DIR) -> list[dict]:
    """Return the closest chunks to `query`, optionally limited by a metadata filter.

    `where` uses Chroma filter syntax, e.g. {"$and": [{"skill_level": "Beginner"}, {"price_egp": {"$lte": 5000}}]}.
    A smaller distance means a closer match.
    """
    client = chromadb.PersistentClient(path=str(store_dir))
    collection = client.get_collection(COLLECTION, embedding_function=None)
    result = collection.query(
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


# constraint name -> (metadata field it relies on, builder of the Chroma filter clause)
CONSTRAINTS = {
    "skill_level": ("skill_level", lambda v: {"skill_level": v}),
    "max_price_egp": ("price_egp", lambda v: {"price_egp": {"$lte": v}}),
    "max_duration_hours": ("duration_hours", lambda v: {"duration_hours": {"$lte": v}}),
    "department": ("department", lambda v: {"department": v}),
    "language": ("language", lambda v: {f"language_{v.lower()}": True}),
    "course_id": ("course_id", lambda v: {"course_id": v}),
    "delivery_mode": ("delivery_mode", lambda v: {"delivery_mode": v}),
}
# When nothing matches, the first name here is dropped first. Level and language come last
# because a course at the wrong level or in the wrong language helps a lead less than one
# that is slightly over budget or longer than asked.
RELAX_ORDER = ["max_duration_hours", "department", "max_price_egp", "skill_level", "language", "delivery_mode", "course_id"]

GAPS = "this field has gaps in the data, so filtering on it would hide courses"
NO_MATCH = "no chunks matched with it"


@dataclass
class Retrieval:
    hits: list[dict]
    applied: dict = field(default_factory=dict)   # constraints that were used in the search
    dropped: list[tuple[str, str]] = field(default_factory=list)  # (constraint, reason)

    @property
    def relaxed(self) -> bool:
        """True when constraints had to be dropped because nothing matched."""
        return any(reason == NO_MATCH for _, reason in self.dropped)


def complete_fields(store_dir: Path = STORE_DIR) -> set[str]:
    """Metadata fields present on every chunk in the store."""
    collection = chromadb.PersistentClient(path=str(store_dir)).get_collection(COLLECTION, embedding_function=None)
    metadatas = collection.get(include=["metadatas"])["metadatas"]
    return {key for key in set().union(*metadatas) if all(key in m for m in metadatas)}


def known_values(field_name: str, store_dir: Path = STORE_DIR) -> list[str]:
    """Distinct values of a metadata field in the store, e.g. the real department names."""
    collection = chromadb.PersistentClient(path=str(store_dir)).get_collection(COLLECTION, embedding_function=None)
    metadatas = collection.get(include=["metadatas"])["metadatas"]
    return sorted({m[field_name] for m in metadatas if field_name in m})


def to_where(constraints: dict) -> dict | None:
    """Combine constraints into one Chroma `where` filter (None when there are none)."""
    clauses = [CONSTRAINTS[name][1](value) for name, value in constraints.items()]
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


def retrieve(query: str, embed, constraints: dict | None = None, n_results: int = 5, store_dir: Path = STORE_DIR) -> Retrieval:
    """Search with the constraints that are safe to use, relaxing them if nothing matches."""
    complete = complete_fields(store_dir)
    active, dropped = {}, []
    for name, value in (constraints or {}).items():
        if name not in CONSTRAINTS:
            dropped.append((name, "unknown constraint"))
        elif CONSTRAINTS[name][0] not in complete:
            dropped.append((name, GAPS))
        else:
            active[name] = value

    while True:
        hits = search(query, embed, n_results=n_results, where=to_where(active), store_dir=store_dir)
        if hits or not active:
            return Retrieval(hits=hits, applied=dict(active), dropped=dropped)
        name = next((n for n in RELAX_ORDER if n in active), next(iter(active)))
        dropped.append((name, NO_MATCH))
        del active[name]


if __name__ == "__main__":
    from ..offline_indexing.embed import hash_embedder
    from ..offline_indexing.store import TEST_STORE_DIR

    embed = hash_embedder()
    cases = {
        "safe filters only": {"skill_level": "Beginner", "max_price_egp": 5000},
        "field with gaps (format)": {"delivery_mode": "Online", "skill_level": "Beginner"},
        "nothing matches (Intermediate under 3,000 EGP)": {"skill_level": "Intermediate", "max_price_egp": 3000},
        "unknown constraint": {"favourite_colour": "blue"},
    }
    for title, constraints in cases.items():
        r = retrieve("course for me", embed, constraints, n_results=5, store_dir=TEST_STORE_DIR)
        print(f"\n{title}\n  asked   : {constraints}\n  applied : {r.applied}\n  dropped : {r.dropped}\n  relaxed : {r.relaxed}")
        print("  hits    :", sorted({h['metadata']['course_id'] for h in r.hits}))
