"""Rerank search results with a cross-encoder.

A cross-encoder reads the query and a text together, which is slower but more precise than
comparing two embeddings. The model (about 80 MB, English only) is downloaded on first use.
"""

import functools
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder


@functools.lru_cache(maxsize=1)
def _load_cross_encoder(model_name: str) -> "CrossEncoder":
    # Imported here because it pulls in torch, which takes seconds to load.
    from sentence_transformers import CrossEncoder

    # The model is public. Without token=False, an expired Hugging Face login blocks it.
    model: CrossEncoder = CrossEncoder(model_name, token=False)
    return model


def rerank(
    query: str,
    items: Sequence[dict[str, Any]],
    *,
    text_field: str,
    top_k: int,
    model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
) -> list[dict[str, Any]]:
    """Return copies of the `top_k` best items, with a `rerank_score`, best first.

    Never raises: if the model cannot be used, the items keep their order and get no score.
    """
    if not items or not query.strip():
        return [dict(item) for item in items[:top_k]]
    try:
        model = _load_cross_encoder(model_name)
        scores = model.predict([(query, str(item.get(text_field) or "")) for item in items])
        scored = [
            {**item, "rerank_score": float(score)}
            for item, score in zip(items, scores, strict=True)
        ]
    except Exception as error:
        print(
            f"WARN: rerank failed ({type(error).__name__}: {error}); returning unranked",
            file=sys.stderr,
        )
        return [dict(item) for item in items[:top_k]]
    return sorted(scored, key=lambda item: item["rerank_score"], reverse=True)[:top_k]
