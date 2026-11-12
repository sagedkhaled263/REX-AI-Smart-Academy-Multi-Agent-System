"""Step 5 of the offline pipeline: run everything and write the results to data/processed/.

Run from the repo root:  python -m src.agent1.offline_indexing.build

Outputs:
  data/processed/chunks.jsonl         one JSON object per line: {chunk_id, text, metadata}
  data/processed/cleaning_report.md   data gaps and source notes for the team
"""
import json
from collections import Counter
from pathlib import Path

from .chunk import build_chunks
from .clean import REPORT_PATH, clean_all, write_report
from .load import DATA_DIR
from .metadata import attach_metadata

CHUNKS_PATH = DATA_DIR / "processed" / "chunks.jsonl"


def write_chunks(records: list[dict], path: Path = CHUNKS_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return path


def build() -> list[dict]:
    """Clean, chunk, attach metadata, and write both output files. Returns the records."""
    cleaned = clean_all()
    write_report(cleaned)
    records = attach_metadata(build_chunks(cleaned), cleaned)
    write_chunks(records)
    return records


if __name__ == "__main__":
    records = build()
    sizes = [len(r["text"]) for r in records]
    print(f"{len(records)} chunks written to {CHUNKS_PATH}")
    print(f"cleaning report written to {REPORT_PATH}")
    print("chunks per section:", dict(Counter(r["metadata"]["section"] for r in records)))
    print("chunks per course :", dict(Counter(r["metadata"]["course_id"] for r in records)))
    print(f"chunk size (chars): min {min(sizes)} | avg {sum(sizes) // len(sizes)} | max {max(sizes)}")
