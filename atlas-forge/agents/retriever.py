"""Retrieval Agent node.

Routes the query to the optimal retrieval strategy via RetrievalRouter, then
applies RRF/DBSF fusion and cross-encoder reranking.

Routing logic (handled by RetrievalRouter):
  simple           → HybridRetriever   (dense + sparse + RRF)
  multi_hop        → HopRAGRetriever   (2-hop with bridge questions)
  graph_heavy      → HybridRetriever   (Neo4j already done by graph_agent)
  policy_sensitive → HybridRetriever   (full hybrid)
  latency_sensitive→ SelfQueryRetriever (pure vector, no LLM overhead)
  global_analytic  → SGRAGRetriever    (StepChain decomposition)

CLaRa memory retriever always runs in parallel inside the router to augment
results from the compressed memory index, regardless of query type.

Sub-query handling: when the planner produced decomposed_queries, we retrieve
for each sub-query independently and merge all results before fusion.
"""

from __future__ import annotations

import asyncio
import os

import structlog

from agents.state import AgentState
from rag.fusion.rrf import reciprocal_rank_fusion
from rag.fusion.dbsf import distribution_based_score_fusion
from rag.reranking.cross_encoder import rerank
from rag.retrieval.router import get_retrieval_router

log = structlog.get_logger(__name__)


def _normalize_graph_chunk(g: dict) -> dict:
    """Convert a GraphRetriever hit into the standard flat chunk format.

    GraphRetriever returns::

        {
            "entity": {"id": ..., "name": ..., "type": ..., "description": ...},
            "neighbors": [{"name": ..., "type": ..., "description": ...}, ...],
            "source_branch": "graph",
            "score": 1.0,
        }

    Fusion (RRF / DBSF) and the cross-encoder reranker both require::

        {"id": ..., "content": ..., "score": ..., "source_branch": ..., ...}

    This function builds a text ``content`` field from the entity description
    and its neighbours so the reranker can score it meaningfully.
    """
    entity = g.get("entity") or {}
    neighbors = g.get("neighbors") or []

    neighbor_lines = "; ".join(
        f"{n.get('name', '?')} ({n.get('type', '?')}): {n.get('description', '').strip()}"
        for n in neighbors[:5]
        if n.get("name")
    )
    entity_desc = (entity.get("description") or "").strip()
    content = f"{entity.get('name', '?')} [{entity.get('type', '?')}]: {entity_desc}"
    if neighbor_lines:
        content += f". Related — {neighbor_lines}"

    return {
        "id": entity.get("id") or entity.get("name") or "graph-unknown",
        "content": content,
        "doc_id": entity.get("id", ""),
        "score": float(g.get("score", 0.8)),
        "metadata": {
            "entity_type": entity.get("type", ""),
            "source": "neo4j",
            "source_branch": "graph",
        },
        "source_branch": "graph",
    }

FUSION_METHOD = os.getenv("FUSION_METHOD", "rrf")
TOP_K_RETRIEVE = int(os.getenv("TOP_K_DENSE", "100"))
TOP_K_RERANK = int(os.getenv("TOP_K_RERANK", "10"))


async def retriever_node(state: AgentState) -> dict:
    """Run routed retrieval + fusion + cross-encoder reranking."""
    queries = state.get("decomposed_queries") or [state["query"]]
    query_type = state.get("query_type", "simple")
    iteration = state.get("iteration_count", 0)
    # Use merged active_filters (user + LLM-extracted) set by filter_extractor_node.
    # Falls back to raw user filters, then None if neither is present.
    filters = state.get("active_filters") or state.get("filters") or None

    log.info(
        "retriever.start",
        queries=len(queries),
        query_type=query_type,
        iteration=iteration,
    )

    router = get_retrieval_router()

    # Fetch from the routed strategy for each sub-query in parallel
    async def fetch_for_query(q: str) -> list[dict]:
        return await router.route_and_retrieve(
            query=q,
            query_type=query_type,
            top_k=TOP_K_RETRIEVE,
            filters=filters,
        )

    per_query_results: list[list[dict]] = await asyncio.gather(
        *[fetch_for_query(q) for q in queries],
        return_exceptions=False,
    )

    # Flatten all retrieved chunks
    all_chunks: list[dict] = []
    for chunks in per_query_results:
        all_chunks.extend(chunks)

    # Separate by source for fusion (dense vs sparse vs everything else)
    dense_chunks = [c for c in all_chunks if c.get("source_branch") in ("dense", "hop_rag", "sg_rag", "self_query", "clara_memory")]
    sparse_chunks = [c for c in all_chunks if c.get("source_branch") == "sparse"]

    # Normalise graph_context into the standard chunk format so fusion can
    # rank it alongside dense/sparse hits.  GraphRetriever.search() returns
    # {"entity": {...}, "neighbors": [...], "score": 1.0}; fusion needs
    # {"id": ..., "content": ..., "score": ..., "source_branch": ...}.
    raw_graph: list[dict] = state.get("graph_context", [])
    graph_chunks: list[dict] = [_normalize_graph_chunk(g) for g in raw_graph]

    # Fuse
    if FUSION_METHOD == "dbsf":
        fused = distribution_based_score_fusion(dense_chunks, sparse_chunks, graph_chunks)
    else:
        fused = reciprocal_rank_fusion(dense_chunks, sparse_chunks, graph_chunks)

    # Rerank to final top-k
    reranked = await rerank(state["query"], fused, top_k=TOP_K_RERANK)

    log.info(
        "retriever.done",
        all_chunks=len(all_chunks),
        fused=len(fused),
        reranked=len(reranked),
        query_type=query_type,
    )

    return {
        "retrieved_chunks": all_chunks,
        "fused_chunks": fused,
        "reranked_chunks": reranked,
        "iteration_count": iteration + 1,
        "telemetry": [
            f"retrieved:{len(reranked)}",
            f"strategy:{query_type}",
        ],
    }
