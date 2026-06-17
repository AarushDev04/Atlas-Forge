"""Dense vector retrieval via Qdrant HNSW."""

from __future__ import annotations

import os

import structlog
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue

from rag.embedding.models import EmbeddingModel

log = structlog.get_logger(__name__)

COLLECTION = os.getenv("QDRANT_COLLECTION", "atlas_forge")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")

_embedder: EmbeddingModel | None = None
_client: AsyncQdrantClient | None = None


def _get_embedder() -> EmbeddingModel:
    global _embedder
    if _embedder is None:
        model = os.getenv("EMBEDDING_MODEL", "BAAI/bge-large-en-v1.5")
        _embedder = EmbeddingModel(model_name=model)
    return _embedder


def _get_client() -> AsyncQdrantClient:
    global _client
    if _client is None:
        _client = AsyncQdrantClient(url=QDRANT_URL)
    return _client


async def dense_search(
    query: str,
    top_k: int = 100,
    filters: dict | None = None,
) -> list[dict]:
    """Run HNSW dense vector search.

    Args:
        query: Natural language query string.
        top_k: Number of candidates to return.
        filters: Optional payload filters (e.g. {"department": "engineering"}).

    Returns:
        List of hit dicts with id, content, score, metadata, source_branch.
    """
    embedder = _get_embedder()
    client = _get_client()

    query_vec = await embedder.embed_query(query)

    qdrant_filter = None
    if filters:
        conditions = [
            FieldCondition(key=k, match=MatchValue(value=v))
            for k, v in filters.items()
        ]
        qdrant_filter = Filter(must=conditions)

    try:
        results = await client.search(
            collection_name=COLLECTION,
            query_vector=("dense", query_vec),
            limit=top_k,
            query_filter=qdrant_filter,
            with_payload=True,
        )
    except Exception as exc:
        log.warning("dense_search.failed", error=str(exc))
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
            "source_branch": "dense",
        })

    log.debug("dense_search.results", query=query[:60], count=len(hits))
    return hits
