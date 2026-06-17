"""Retrieval Router — dispatches queries to the right retrieval strategy.

Query-type → retrieval-strategy mapping (ported from RAG-System-Max):

  simple          → HybridRetriever  (dense + sparse + RRF — default path)
  multi_hop       → HopRAGRetriever  (2-hop dense with bridge questions)
  graph_heavy     → HybridRetriever  (Neo4j already done by graph_agent node)
  policy_sensitive→ HybridRetriever  (full hybrid for compliance context)
  latency_sensitive→ SelfQueryRetriever (pure vector, no LLM overhead)
  global_analytic → SGRAGRetriever   (StepChain decomposition)

CLaRaMemRetriever always runs in parallel alongside the primary retriever
via asyncio.gather to augment results from the compressed memory index.

The router returns a deduplicated merged list:
  primary chunks first, then any non-duplicate CLaRa memory chunks.
"""

from __future__ import annotations

import asyncio

import structlog

from rag.retrieval.clara_memory import clara_memory_search
from rag.retrieval.hoprag import hoprag_search
from rag.retrieval.selfquery import selfquery_search
from rag.retrieval.sgrag import sgrag_search

log = structlog.get_logger(__name__)


async def _hybrid_search(
    query: str,
    top_k: int,
    filters: dict | None,
) -> list[dict]:
    """Dense + sparse retrieval combined — delegates to the existing helpers.

    The actual RRF/DBSF fusion and cross-encoder reranking happens in the
    ``retriever_node`` after the router returns raw candidates, so this
    function just returns the union of dense and sparse hits.
    """
    from rag.retrieval.dense import dense_search
    from rag.retrieval.sparse import sparse_search

    dense_hits, sparse_hits = await asyncio.gather(
        dense_search(query, top_k=top_k, filters=filters),
        sparse_search(query, top_k=top_k, filters=filters),
        return_exceptions=True,
    )
    hits: list[dict] = []
    if isinstance(dense_hits, list):
        hits.extend(dense_hits)
    if isinstance(sparse_hits, list):
        hits.extend(sparse_hits)
    return hits


# Strategy function type alias (for documentation clarity)
_RetrievalFn = type(hoprag_search)

# Mapping from query_type string to the async search function
_STRATEGY_MAP: dict[str, _RetrievalFn] = {
    "simple": _hybrid_search,
    "multi_hop": hoprag_search,
    "graph_heavy": _hybrid_search,
    "policy_sensitive": _hybrid_search,
    "latency_sensitive": selfquery_search,
    "global_analytic": sgrag_search,
}

_DEFAULT_STRATEGY = _hybrid_search


class RetrievalRouter:
    """Route a query to the optimal retrieval strategy + augment with CLaRa.

    Usage::

        router = RetrievalRouter()
        chunks = await router.route_and_retrieve(
            query="What caused INC-1003?",
            query_type="simple",
            top_k=10,
        )
    """

    async def route_and_retrieve(
        self,
        query: str,
        query_type: str | None = None,
        top_k: int = 10,
        filters: dict | None = None,
    ) -> list[dict]:
        """Classify → dispatch → augment with CLaRa memory.

        1. Select retrieval strategy based on query_type.
        2. Run primary retriever + CLaRa memory retriever concurrently.
        3. Merge: primary chunks first, then non-duplicate CLaRa additions.

        Args:
            query: The query string to retrieve for.
            query_type: One of the Atlas Forge query type literals.
                        Defaults to "simple" if None or unrecognised.
            top_k: Candidate count passed to the primary retriever.
            filters: Optional payload filters (department, doc_id, etc.).

        Returns:
            Merged, deduplicated list of hit dicts. Length ≤ top_k + 2
            (primary up to top_k, plus up to 2 CLaRa memory augments).
        """
        strategy = _STRATEGY_MAP.get(query_type or "simple", _DEFAULT_STRATEGY)
        strategy_name = strategy.__name__

        log.info(
            "retrieval_router.dispatching",
            query_type=query_type,
            strategy=strategy_name,
            query=query[:80],
        )

        # Primary + CLaRa memory run concurrently
        primary_chunks, clara_chunks = await asyncio.gather(
            strategy(query, top_k=top_k, filters=filters),
            clara_memory_search(query, top_k=2),
            return_exceptions=True,
        )

        # Graceful fallback if primary fails
        if isinstance(primary_chunks, Exception):
            log.warning(
                "retrieval_router.primary_failed",
                strategy=strategy_name,
                error=str(primary_chunks),
            )
            primary_chunks = []

        if isinstance(clara_chunks, Exception):
            log.debug("retrieval_router.clara_failed", error=str(clara_chunks))
            clara_chunks = []

        # Merge: primary first, then novel CLaRa additions.
        # Use .get("id", "") to guard against chunks that lack an id field —
        # malformed chunks are kept (empty-string id) and not incorrectly deduped.
        seen: set[str] = {c.get("id", "") for c in primary_chunks if c.get("id")}
        merged: list[dict] = list(primary_chunks)
        for chunk in clara_chunks:
            cid = chunk.get("id", "")
            if cid and cid not in seen:
                merged.append(chunk)
                seen.add(cid)

        log.info(
            "retrieval_router.done",
            primary=len(primary_chunks),
            clara_added=len(merged) - len(primary_chunks),
            total=len(merged),
        )
        return merged[: top_k + 2]


# Module-level singleton
_router: RetrievalRouter | None = None


def get_retrieval_router() -> RetrievalRouter:
    global _router
    if _router is None:
        _router = RetrievalRouter()
    return _router
