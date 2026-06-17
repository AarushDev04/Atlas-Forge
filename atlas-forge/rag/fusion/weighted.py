"""Weighted score fusion — manually tuned branch weights."""

from __future__ import annotations

from collections import defaultdict

DEFAULT_WEIGHTS = {
    "dense": 0.5,
    "sparse": 0.3,
    "graph": 0.2,
}


def weighted_score_fusion(
    *ranked_lists: list[dict],
    weights: dict[str, float] | None = None,
    id_field: str = "id",
) -> list[dict]:
    """Fuse ranked lists by weighting scores per source branch.

    Each hit's score is multiplied by the weight of its source_branch.

    Args:
        *ranked_lists: Hit lists.  Each hit should have a ``source_branch`` key.
        weights: Dict mapping branch name → weight.
        id_field: Unique identifier field.

    Returns:
        Merged ranked list.
    """
    weights = weights or DEFAULT_WEIGHTS
    scores: dict[str, float] = defaultdict(float)
    docs: dict[str, dict] = {}

    for ranked_list in ranked_lists:
        for hit in ranked_list:
            doc_id = hit.get(id_field, "")
            if not doc_id:
                continue
            branch = hit.get("source_branch", "dense")
            w = weights.get(branch, 0.33)
            scores[doc_id] += hit.get("score", 0.0) * w
            if doc_id not in docs:
                docs[doc_id] = hit

    fused = []
    for doc_id, score in sorted(scores.items(), key=lambda x: x[1], reverse=True):
        hit = docs[doc_id].copy()
        hit["score"] = score
        fused.append(hit)

    return fused
