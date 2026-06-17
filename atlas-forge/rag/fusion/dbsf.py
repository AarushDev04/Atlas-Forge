"""Distribution-Based Score Fusion (DBSF).

Normalises each retrieval branch's scores to [0, 1] based on the mean
and standard deviation of that branch's score distribution, then adds
the normalised scores.  More principled than raw score combination when
branches have different score scales (e.g. BM25 vs cosine similarity).

Reference: Qdrant documentation on hybrid search / score fusion.
"""

from __future__ import annotations

import math
from collections import defaultdict


def _normalize_scores(hits: list[dict]) -> list[dict]:
    """Z-score normalise then min-max scale to [0, 1]."""
    if not hits:
        return hits

    raw = [h.get("score", 0.0) for h in hits]
    mean = sum(raw) / len(raw)
    std = math.sqrt(sum((s - mean) ** 2 for s in raw) / len(raw)) or 1e-8

    z_scores = [(s - mean) / std for s in raw]
    z_min, z_max = min(z_scores), max(z_scores)
    denom = (z_max - z_min) or 1e-8

    normalised = []
    for hit, z in zip(hits, z_scores):
        h = hit.copy()
        h["score"] = (z - z_min) / denom
        normalised.append(h)
    return normalised


def distribution_based_score_fusion(
    *ranked_lists: list[dict],
    id_field: str = "id",
) -> list[dict]:
    """Fuse multiple ranked lists using Distribution-Based Score Fusion.

    Args:
        *ranked_lists: Any number of ranked hit lists.
        id_field: The dict key used as the unique document identifier.

    Returns:
        Merged and re-ranked list ordered by descending DBSF score.
    """
    scores: dict[str, float] = defaultdict(float)
    docs: dict[str, dict] = {}

    for ranked_list in ranked_lists:
        normalised = _normalize_scores(ranked_list)
        for hit in normalised:
            doc_id = hit.get(id_field, "")
            if not doc_id:
                continue
            scores[doc_id] += hit["score"]
            if doc_id not in docs:
                docs[doc_id] = hit

    fused = []
    for doc_id, score in sorted(scores.items(), key=lambda x: x[1], reverse=True):
        hit = docs[doc_id].copy()
        hit["score"] = score
        hit["dbsf_score"] = score
        fused.append(hit)

    return fused
