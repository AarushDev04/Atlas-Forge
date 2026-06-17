"""Cross-encoder reranker — second-stage precision boost.

Takes the fused candidate pool (e.g. top-200) and scores each
(query, passage) pair jointly.  Much more accurate than bi-encoder
similarity but too slow to run over the full corpus.

Model: BAAI/bge-reranker-large (default) or cross-encoder/ms-marco-MiniLM-L-12-v2
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import structlog

log = structlog.get_logger(__name__)

RERANKER_MODEL = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-large")
_reranker_cache: Any = None


def _get_reranker():
    global _reranker_cache
    if _reranker_cache is None:
        try:
            from sentence_transformers import CrossEncoder
            log.info("reranker.loading", model=RERANKER_MODEL)
            _reranker_cache = CrossEncoder(RERANKER_MODEL, max_length=512)
        except Exception as exc:
            log.warning("reranker.load_failed", error=str(exc))
            _reranker_cache = "unavailable"
    return _reranker_cache


async def rerank(
    query: str,
    candidates: list[dict],
    top_k: int = 10,
) -> list[dict]:
    """Rerank candidate chunks using a cross-encoder model.

    Args:
        query: The original user query.
        candidates: Fused hit list from RRF/DBSF.
        top_k: Final number of chunks to keep.

    Returns:
        Top-k chunks re-ordered by cross-encoder score.
    """
    if not candidates:
        return []

    # Cap candidates to avoid OOM — cross-encoder is O(n) not O(1)
    candidates = candidates[:200]

    loop = asyncio.get_running_loop()
    reranked = await loop.run_in_executor(None, _sync_rerank, query, candidates, top_k)
    return reranked


def _sync_rerank(query: str, candidates: list[dict], top_k: int) -> list[dict]:
    reranker = _get_reranker()

    if reranker == "unavailable":
        # Fallback: return candidates as-is up to top_k
        return candidates[:top_k]

    texts = []
    for c in candidates:
        content = c.get("content", "")
        if not content and isinstance(c.get("chunk"), dict):
            content = c["chunk"].get("content", "")
        texts.append([query, content[:512]])

    try:
        scores = reranker.predict(texts)
        scored = sorted(
            zip(candidates, scores),
            key=lambda x: x[1],
            reverse=True,
        )
        result = []
        for hit, score in scored[:top_k]:
            h = hit.copy()
            h["rerank_score"] = float(score)
            h["score"] = float(score)   # override fusion score with reranker score
            result.append(h)
        return result
    except Exception as exc:
        log.warning("cross_encoder.rerank_failed", error=str(exc))
        return candidates[:top_k]
