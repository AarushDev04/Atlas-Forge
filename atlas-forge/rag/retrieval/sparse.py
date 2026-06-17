"""Sparse retrieval — BM25 (OpenSearch) or SPLADE sparse vectors (Qdrant)."""

from __future__ import annotations

import os

import structlog

log = structlog.get_logger(__name__)

BACKEND = os.getenv("SPARSE_BACKEND", "opensearch")   # "opensearch" | "qdrant_sparse"


async def sparse_search(
    query: str,
    top_k: int = 100,
    filters: dict | None = None,
) -> list[dict]:
    """Dispatch to BM25 (OpenSearch) or SPLADE sparse (Qdrant)."""
    if BACKEND == "qdrant_sparse":
        return await _qdrant_sparse_search(query, top_k, filters)
    return await _bm25_search(query, top_k, filters)


async def _bm25_search(
    query: str,
    top_k: int,
    filters: dict | None,
) -> list[dict]:
    """BM25 retrieval via OpenSearch — true lexical matching."""
    from rag.indexing.opensearch_indexer import OpenSearchIndexer

    try:
        indexer = OpenSearchIndexer()
        return await indexer.search(query, top_k=top_k, filters=filters)
    except Exception as exc:
        log.warning("bm25_search.failed", error=str(exc))
        return []


async def _qdrant_sparse_search(
    query: str,
    top_k: int,
    filters: dict | None,
) -> list[dict]:
    """Sparse vector retrieval via Qdrant SPLADE index."""
    import os
    from qdrant_client import AsyncQdrantClient
    from qdrant_client.models import Filter, FieldCondition, MatchValue
    from rag.embedding.models import SparseEmbeddingModel

    client = AsyncQdrantClient(url=os.getenv("QDRANT_URL", "http://localhost:6333"))
    collection = os.getenv("QDRANT_COLLECTION", "atlas_forge")

    sparse_model = SparseEmbeddingModel()
    sparse_vec = sparse_model.encode(query)

    qdrant_filter = None
    if filters:
        conditions = [FieldCondition(key=k, match=MatchValue(value=v)) for k, v in filters.items()]
        qdrant_filter = Filter(must=conditions)

    try:
        results = await client.search(
            collection_name=collection,
            query_vector=("sparse", {"indices": list(sparse_vec.keys()), "values": list(sparse_vec.values())}),
            limit=top_k,
            query_filter=qdrant_filter,
            with_payload=True,
        )
    except Exception as exc:
        log.warning("qdrant_sparse_search.failed", error=str(exc))
        return []

    hits = []
    for r in results:
        payload = r.payload or {}
        hits.append({
            "id": str(r.id),
            "content": payload.get("content", ""),
            "doc_id": payload.get("doc_id", ""),
            "score": float(r.score),
            "metadata": {k: v for k, v in payload.items() if k != "content"},
            "source_branch": "sparse",
        })
    return hits
