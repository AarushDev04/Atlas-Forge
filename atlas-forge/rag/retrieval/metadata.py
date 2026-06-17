"""Metadata-filtered retrieval helper.

Wraps dense + sparse search with strong payload filters for well-specified
queries (e.g. "show me all SEV1 incidents from engineering").

Deduplicates by chunk ID and returns results scored by max-score-across-branches
so the fusion layer has a clean, non-redundant candidate set.
"""

from __future__ import annotations

import asyncio

from rag.retrieval.dense import dense_search
from rag.retrieval.sparse import sparse_search


async def metadata_filtered_search(
    query: str,
    filters: dict,
    top_k: int = 50,
    use_dense: bool = True,
    use_sparse: bool = True,
) -> list[dict]:
    """Combined dense + sparse search with mandatory metadata filters.

    Args:
        query: Natural language query string.
        filters: Non-empty metadata filter dict passed to both stores.
                 Supported keys: department, source, author, tags (list).
        top_k: Maximum results to return after deduplication.
        use_dense: Include Qdrant dense vector results.
        use_sparse: Include OpenSearch BM25 results.

    Returns:
        Deduplicated list of hit dicts, highest-scoring first.
        source_branch is set to "metadata_filtered".
    """
    tasks = []
    if use_dense:
        tasks.append(dense_search(query, top_k=top_k, filters=filters))
    if use_sparse:
        tasks.append(sparse_search(query, top_k=top_k, filters=filters))

    all_results = await asyncio.gather(*tasks, return_exceptions=False)

    # Deduplicate by chunk ID, keeping the highest score seen across branches
    seen: dict[str, dict] = {}
    for branch_hits in all_results:
        for hit in branch_hits:
            hid = hit["id"]
            if hid not in seen or hit["score"] > seen[hid]["score"]:
                seen[hid] = {**hit, "source_branch": "metadata_filtered"}

    merged = sorted(seen.values(), key=lambda h: h["score"], reverse=True)
    return merged[:top_k]
