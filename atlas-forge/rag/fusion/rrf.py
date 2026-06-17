"""Reciprocal Rank Fusion (RRF).

RRF is a parameter-light fusion method that combines ranked lists from
multiple retrieval branches.  Score formula: sum(1 / (k + rank_i))
where k=60 is the smoothing constant.

Reference: Cormack, Clarke & Buettcher, SIGIR 2009.
"""

from __future__ import annotations

from collections import defaultdict

RRF_K = 60   # standard smoothing constant


def reciprocal_rank_fusion(
    *ranked_lists: list[dict],
    k: int = RRF_K,
    id_field: str = "id",
) -> list[dict]:
    """Fuse multiple ranked lists using Reciprocal Rank Fusion.

    Args:
        *ranked_lists: Any number of ranked hit lists. Each hit must have
                       at least ``id_field`` and ``content`` keys.
        k: RRF smoothing constant.
        id_field: The dict key used as the unique document identifier.

    Returns:
        Merged and re-ranked list ordered by descending RRF score.
    """
    scores: dict[str, float] = defaultdict(float)
    docs: dict[str, dict] = {}

    for ranked_list in ranked_lists:
        for rank, hit in enumerate(ranked_list, start=1):
            doc_id = hit.get(id_field, "")
            if not doc_id:
                continue
            scores[doc_id] += 1.0 / (k + rank)
            if doc_id not in docs:
                docs[doc_id] = hit

    fused = []
    for doc_id, score in sorted(scores.items(), key=lambda x: x[1], reverse=True):
        hit = docs[doc_id].copy()
        hit["score"] = score
        hit["rrf_score"] = score
        fused.append(hit)

    return fused
