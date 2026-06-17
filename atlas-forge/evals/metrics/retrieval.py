"""Retrieval quality metrics: Recall@k, MRR, nDCG@k, Precision@k.

These are the IR metrics most frequently cited in RAG engineering interviews
and job descriptions.  Implemented from scratch to show understanding.
"""

from __future__ import annotations

import math


def recall_at_k(
    retrieved_ids: list[str],
    relevant_ids: set[str],
    k: int,
) -> float:
    """Fraction of relevant documents found in top-k retrieved results.

    recall@k = |retrieved[:k] ∩ relevant| / |relevant|
    """
    if not relevant_ids:
        return 0.0
    top_k = set(retrieved_ids[:k])
    return len(top_k & relevant_ids) / len(relevant_ids)


def precision_at_k(
    retrieved_ids: list[str],
    relevant_ids: set[str],
    k: int,
) -> float:
    """Fraction of top-k retrieved documents that are relevant.

    precision@k = |retrieved[:k] ∩ relevant| / k
    """
    if k == 0:
        return 0.0
    top_k = retrieved_ids[:k]
    return sum(1 for doc_id in top_k if doc_id in relevant_ids) / k


def reciprocal_rank(
    retrieved_ids: list[str],
    relevant_ids: set[str],
) -> float:
    """1 / rank of the first relevant document (0 if none found)."""
    for rank, doc_id in enumerate(retrieved_ids, start=1):
        if doc_id in relevant_ids:
            return 1.0 / rank
    return 0.0


def mean_reciprocal_rank(
    results: list[tuple[list[str], set[str]]],
) -> float:
    """MRR averaged across multiple queries.

    Args:
        results: List of (retrieved_ids, relevant_ids) tuples.
    """
    if not results:
        return 0.0
    return sum(reciprocal_rank(r, rel) for r, rel in results) / len(results)


def ndcg_at_k(
    retrieved_ids: list[str],
    relevant_ids: set[str],
    k: int,
    relevance_scores: dict[str, float] | None = None,
) -> float:
    """Normalised Discounted Cumulative Gain at k.

    Uses binary relevance by default; pass relevance_scores for graded relevance.
    """
    if not relevant_ids:
        return 0.0

    def gain(doc_id: str) -> float:
        if relevance_scores:
            return relevance_scores.get(doc_id, 0.0)
        return 1.0 if doc_id in relevant_ids else 0.0

    def discount(rank: int) -> float:
        return 1.0 / math.log2(rank + 1)

    # DCG@k
    dcg = sum(
        gain(doc_id) * discount(rank)
        for rank, doc_id in enumerate(retrieved_ids[:k], start=1)
    )

    # IDCG@k — ideal ordering
    ideal_gains = sorted(
        [gain(doc_id) for doc_id in relevant_ids],
        reverse=True,
    )
    idcg = sum(
        g * discount(rank)
        for rank, g in enumerate(ideal_gains[:k], start=1)
    )

    return dcg / idcg if idcg > 0 else 0.0


def compute_retrieval_metrics(
    results: list[dict],
    k_values: list[int] = None,
) -> dict[str, float]:
    """Compute all retrieval metrics for a batch of eval results.

    Args:
        results: List of {"retrieved_ids": [...], "relevant_ids": [...]} dicts.
        k_values: List of k values to evaluate at.

    Returns:
        Dict with all metric values.
    """
    k_values = k_values or [1, 3, 5, 10]
    metrics = {}

    for k in k_values:
        recalls = []
        precisions = []
        ndcgs = []

        for r in results:
            retrieved = r["retrieved_ids"]
            relevant = set(r["relevant_ids"])
            recalls.append(recall_at_k(retrieved, relevant, k))
            precisions.append(precision_at_k(retrieved, relevant, k))
            ndcgs.append(ndcg_at_k(retrieved, relevant, k))

        metrics[f"recall@{k}"] = sum(recalls) / len(recalls) if recalls else 0.0
        metrics[f"precision@{k}"] = sum(precisions) / len(precisions) if precisions else 0.0
        metrics[f"ndcg@{k}"] = sum(ndcgs) / len(ndcgs) if ndcgs else 0.0

    mrr_inputs = [
        (r["retrieved_ids"], set(r["relevant_ids"])) for r in results
    ]
    metrics["mrr"] = mean_reciprocal_rank(mrr_inputs)
    metrics["n_queries"] = len(results)

    return metrics
