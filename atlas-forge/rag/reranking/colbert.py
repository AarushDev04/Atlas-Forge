"""ColBERT late-interaction reranker (stretch goal).

ColBERT computes token-level MaxSim between query and passage token
embeddings, providing higher precision than bi-encoders at lower
latency than cross-encoders.

Requires: pip install ragatouille
"""

from __future__ import annotations

import asyncio
import structlog

log = structlog.get_logger(__name__)


async def colbert_rerank(
    query: str,
    candidates: list[dict],
    top_k: int = 10,
    model: str = "colbert-ir/colbertv2.0",
) -> list[dict]:
    """Rerank using ColBERT MaxSim scoring.

    Falls back to cross-encoder reranker if RAGatouille is not installed.
    """
    try:
        from ragatouille import RAGPretrainedModel

        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None, _sync_colbert_rerank, query, candidates, top_k, model
        )
        return result
    except ImportError:
        log.warning("colbert.ragatouille_not_installed_falling_back")
        from rag.reranking.cross_encoder import rerank
        return await rerank(query, candidates, top_k)


def _sync_colbert_rerank(
    query: str,
    candidates: list[dict],
    top_k: int,
    model_name: str,
) -> list[dict]:
    from ragatouille import RAGPretrainedModel

    colbert = RAGPretrainedModel.from_pretrained(model_name)
    passages = [c.get("content", "")[:512] for c in candidates]

    try:
        results = colbert.rerank(query=query, documents=passages, k=top_k)
        id_to_hit = {c.get("id", str(i)): c for i, c in enumerate(candidates)}
        reranked = []
        for r in results:
            idx = r.get("result_index", 0)
            hit = candidates[idx].copy() if idx < len(candidates) else {}
            hit["score"] = r.get("score", 0.0)
            hit["colbert_score"] = r.get("score", 0.0)
            reranked.append(hit)
        return reranked
    except Exception as exc:
        log.warning("colbert.rerank_failed", error=str(exc))
        return candidates[:top_k]
