"""CLaRa Memory Retriever — searches the compressed memory index.

Runs in parallel alongside the primary retriever to augment results with
compressed memory representations that dense search may miss.

Uses the ``clara_memory_index`` Qdrant collection created during ingestion.
Collection name is configurable via the QDRANT_CLARA_COLLECTION env var.
"""

from __future__ import annotations

import os

import structlog
from qdrant_client import AsyncQdrantClient

from rag.embedding.models import EmbeddingModel

log = structlog.get_logger(__name__)

CLARA_COLLECTION = os.getenv("QDRANT_CLARA_COLLECTION", "clara_memory_index")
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


async def clara_memory_search(
    query: str,
    top_k: int = 2,
) -> list[dict]:
    """Search the CLaRa memory index.

    Returns at most ``top_k`` chunks (default 2 — memory augmentation,
    not primary retrieval). Returns an empty list gracefully if the
    collection does not exist yet (i.e. before any CLaRa ingestion).

    Args:
        query: Natural language query string.
        top_k: Number of compressed memory entries to return.

    Returns:
        List of hit dicts compatible with the retriever hit format.
    """
    embedder = _get_embedder()
    client = _get_client()

    try:
        query_vec = await embedder.embed_query(query)
        results = await client.search(
            collection_name=CLARA_COLLECTION,
            query_vector=query_vec,
            limit=top_k,
            with_payload=True,
        )
    except Exception as exc:
        # Collection may not exist yet — fail silently
        log.debug("clara_memory_search.unavailable", error=str(exc))
        return []

    hits = []
    for r in results:
        payload = r.payload or {}
        # Prefer the compressed encoding; fall back to original text
        content = payload.get("encoded_text") or payload.get("original_text", "")
        hits.append({
            "id": str(r.id),
            "content": content,
            "doc_id": payload.get("doc_id", ""),
            "score": float(r.score),
            "metadata": {k: v for k, v in payload.items() if k not in ("content", "encoded_text", "original_text")},
            "source_branch": "clara_memory",
        })

    log.debug("clara_memory_search.results", query=query[:60], count=len(hits))
    return hits
