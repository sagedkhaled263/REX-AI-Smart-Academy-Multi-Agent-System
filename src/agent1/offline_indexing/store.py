"""Step 7 of the offline pipeline: save the embedded chunks in a Chroma vector store.

Searching the store is done by the online side (src/online_pipeline/retrieval.py).

Run from the repo root:
  python -m src.agent1.offline_indexing.store                    embeds with the local sentence-transformers model
  python -m src.agent1.offline_indexing.store --test-embedder    stand-in embedder, separate test store, no model download
"""
import sys
from pathlib import Path

import chromadb

from .embed import hash_embedder, sentence_transformer_embedder
from .load import DATA_DIR
from .metadata import build_records

COLLECTION = "rex_courses"
STORE_DIR = DATA_DIR / "vectorstore"
TEST_STORE_DIR = DATA_DIR / "vectorstore_test"
ADD_BATCH = 100


def flatten_metadata(metadata: dict) -> dict:
    """Chroma accepts only plain values (text, numbers, booleans), so lists are joined into text.

    None and empty values are dropped. Each language also becomes a true/false field
    (language_english, language_arabic) so it can be used in a filter.
    """
    flat = {}
    for key, value in metadata.items():
        if value is None or value == []:
            continue
        flat[key] = ", ".join(str(v) for v in value) if isinstance(value, list) else value
    for language in metadata.get("language") or []:
        flat[f"language_{language.lower()}"] = True
    return flat


def build_store(records: list[dict], embed, store_dir: Path = STORE_DIR):
    """Embed every chunk's text and save text, vector and metadata. Replaces any existing collection."""
    client = chromadb.PersistentClient(path=str(store_dir))
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    collection = client.create_collection(
        COLLECTION, embedding_function=None, configuration={"hnsw": {"space": "cosine"}}
    )
    for i in range(0, len(records), ADD_BATCH):
        batch = records[i:i + ADD_BATCH]
        texts = [r["text"] for r in batch]
        collection.add(
            ids=[r["chunk_id"] for r in batch],
            documents=texts,
            embeddings=embed(texts),
            metadatas=[flatten_metadata(r["metadata"]) for r in batch],
        )
    return collection



if __name__ == "__main__":
    use_test = "--test-embedder" in sys.argv
    embed = hash_embedder() if use_test else sentence_transformer_embedder()
    store_dir = TEST_STORE_DIR if use_test else STORE_DIR
    records = build_records()
    collection = build_store(records, embed, store_dir)
    sample = collection.get(limit=1, include=["embeddings"])
    print(f"{collection.count()} chunks stored in {store_dir}")
    print(f"vector length: {len(sample['embeddings'][0])}")
