"""SelfQuery Retriever — pure vector lookup for latency-sensitive queries.

No LLM calls, no reranking. Fastest retrieval path.
Used when query_type == "latency_sensitive".
"""

from __future__ import annotations

import structlog

from rag.retrieval.dense import dense_search

log = structlog.get_logger(__name__)


async def selfquery_search(
    query: str,
    top_k: int = 10,
    filters: dict | None = None,
) -> list[dict]:
    """Direct vector lookup with no LLM overhead.

    Embeds the query and returns the top-k nearest neighbours from the
    dense index. No bridging questions, no query decomposition, no
    reranking — minimum latency path.

    Args:
        query: Natural language query string.
        top_k: Number of results to return.
        filters: Optional payload filters.

    Returns:
        List of hit dicts with source_branch="self_query".
    """
    hits = await dense_search(query, top_k=top_k, filters=filters)
    for hit in hits:
        hit["source_branch"] = "self_query"
    log.debug("selfquery_search.results", query=query[:60], count=len(hits))
    return hits
