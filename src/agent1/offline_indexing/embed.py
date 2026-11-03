"""Step 6 of the offline pipeline: turn chunk text into embeddings.

An embedder is a function: embed(texts, is_query=False) -> list of vectors (one list of floats per text).
Chunks are embedded with is_query=False; a lead's question is embedded with is_query=True.
Only the chunk `text` is embedded; the metadata is stored beside it, not inside the vector.
"""
import hashlib
import math
import re

# Multilingual (Arabic and English), 384-dimension vectors, reads up to 512 tokens, about 470 MB on first download.
EMBED_MODEL = "intfloat/multilingual-e5-small"
BATCH_SIZE = 32


def sentence_transformer_embedder(model_name: str = EMBED_MODEL):
    """Return an embedder that runs a sentence-transformers model on this machine (no API, no key).

    It is a LangChain `Embeddings` object (embed_documents / embed_query), and it can still be called the old way,
    embed(texts, is_query=False), which is what the store and the retrieval code use.
    The e5 models expect a prefix: "passage: " on texts to be searched, "query: " on questions.
    Vectors are normalised, so cosine distance in the store is meaningful.
    """
    from langchain_core.embeddings import Embeddings
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(model_name)

    class E5Embeddings(Embeddings):
        def _encode(self, texts: list[str], prefix: str) -> list[list[float]]:
            vectors = model.encode([prefix + t for t in texts], batch_size=BATCH_SIZE,
                                   normalize_embeddings=True, show_progress_bar=False)
            return vectors.tolist()

        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return self._encode(texts, "passage: ")

        def embed_query(self, text: str) -> list[float]:
            return self._encode([text], "query: ")[0]

        def __call__(self, texts: list[str], is_query: bool = False) -> list[list[float]]:
            return self._encode(texts, "query: " if is_query else "passage: ")

    return E5Embeddings()


def hash_embedder(dim: int = 256):
    """Stand-in embedder for testing the store without downloading a model. NOT semantic.

    It counts hashed words into a fixed-size vector, so texts that share words end up close.
    Never mix its vectors with real embeddings: use a separate store directory.
    """

    def embed(texts: list[str], is_query: bool = False) -> list[list[float]]:
        vectors = []
        for text in texts:
            vec = [0.0] * dim
            for word in re.findall(r"\w+", text.lower()):
                vec[int(hashlib.sha1(word.encode("utf-8")).hexdigest(), 16) % dim] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors

    return embed
