"""Text embeddings for pgvector similarity search.

First real call downloads ~90MB model; use fast=True for tests and CI.

Fast vectors are derived from a hash, so only identical texts are similar. Never mix
fast and real vectors in one table.
"""

import functools
import hashlib
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

EMBEDDING_DIM = 384
MODEL_NAME = "all-MiniLM-L6-v2"


@functools.lru_cache(maxsize=1)
def _get_model() -> "SentenceTransformer":
    """Load the model once, on first use."""
    # Imported here because it pulls in torch, which takes seconds to load.
    from sentence_transformers import SentenceTransformer

    # The model is public. Without token=False, an expired Hugging Face login blocks it.
    return SentenceTransformer(MODEL_NAME, token=False)


def _hash_embedding(text: str) -> list[float]:
    """Expand SHA-256 digests of the text into a deterministic unit vector."""
    values: list[float] = []
    block = 0
    while len(values) < EMBEDDING_DIM:
        digest = hashlib.sha256(f"{block}:{text}".encode()).digest()
        for start in range(0, len(digest), 4):
            number = int.from_bytes(digest[start : start + 4], "big")
            values.append(number / 0xFFFFFFFF * 2 - 1)  # scale to [-1, 1]
        block += 1
    norm = math.sqrt(sum(value * value for value in values))
    return [value / norm for value in values]


def embed_text(text: str, fast: bool = False) -> list[float]:
    """Return a unit-length, 384-dimensional embedding of one text."""
    if fast:
        return _hash_embedding(text)
    vector: list[float] = _get_model().encode(text, normalize_embeddings=True).tolist()
    return vector


def embed_batch(texts: list[str], fast: bool = False) -> list[list[float]]:
    """Return one embedding per text, in order."""
    if fast:
        return [embed_text(text, fast=True) for text in texts]
    vectors: list[list[float]] = (
        _get_model().encode(texts, normalize_embeddings=True, batch_size=32).tolist()
    )
    return vectors
