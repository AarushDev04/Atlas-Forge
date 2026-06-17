"""Qdrant indexer — dense + sparse hybrid collection with payload indexes.

Payload indexes enable efficient metadata filtering:
  department  (keyword) — filter by org unit
  source      (keyword) — filter by document type
  author      (keyword) — filter by document author
  trust_score (float)   — filter by minimum quality score
  created_at  (keyword) — stored as ISO string; range queries via date cast
  chunk_index (integer) — page/chunk position within the document

DENSE_DIM is read from QDRANT_VECTOR_DIM env var (default 1024 for bge-large).
Set to 2048 when using jinaai/jina-embeddings-v4.
"""

from __future__ import annotations

import os
from typing import Any

import structlog
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    HnswConfigDiff,
    OptimizersConfigDiff,
    PayloadSchemaType,
    PointStruct,
    SparseIndexParams,
    SparseVectorParams,
    VectorParams,
    VectorsConfig,
)

from rag.schemas import Chunk

log = structlog.get_logger(__name__)

COLLECTION = os.getenv("QDRANT_COLLECTION", "atlas_forge")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
DENSE_DIM = int(os.getenv("QDRANT_VECTOR_DIM", "1024"))


class QdrantIndexer:
    """Manages Qdrant collection with dense + sparse hybrid support."""

    def __init__(self):
        self.client = AsyncQdrantClient(url=QDRANT_URL)
        self.collection = COLLECTION

    async def ensure_collection(self) -> None:
        """Create collection and payload indexes if they do not exist."""
        existing = {c.name for c in (await self.client.get_collections()).collections}
        if self.collection not in existing:
            await self.client.create_collection(
                collection_name=self.collection,
                vectors_config=VectorsConfig(
                    dense=VectorParams(
                        size=DENSE_DIM,
                        distance=Distance.COSINE,
                        hnsw_config=HnswConfigDiff(m=16, ef_construct=100),
                    )
                ),
                sparse_vectors_config={
                    "sparse": SparseVectorParams(index=SparseIndexParams(on_disk=False))
                },
                optimizers_config=OptimizersConfigDiff(
                    indexing_threshold=10_000,
                ),
            )
            log.info("qdrant.collection_created", collection=self.collection)

        # Create payload indexes for all filterable fields.
        # Qdrant silently ignores duplicate index creation.
        await self._ensure_payload_indexes()

    async def _ensure_payload_indexes(self) -> None:
        """Create payload indexes for fast metadata filtering."""
        keyword_fields = ["department", "source", "author", "chunk_id", "doc_id"]
        float_fields = ["trust_score"]
        integer_fields = ["chunk_index", "version"]

        for field in keyword_fields:
            try:
                await self.client.create_payload_index(
                    collection_name=self.collection,
                    field_name=field,
                    field_schema=PayloadSchemaType.KEYWORD,
                )
            except Exception:
                pass  # Already exists or unsupported — safe to ignore

        for field in float_fields:
            try:
                await self.client.create_payload_index(
                    collection_name=self.collection,
                    field_name=field,
                    field_schema=PayloadSchemaType.FLOAT,
                )
            except Exception:
                pass

        for field in integer_fields:
            try:
                await self.client.create_payload_index(
                    collection_name=self.collection,
                    field_name=field,
                    field_schema=PayloadSchemaType.INTEGER,
                )
            except Exception:
                pass

        log.debug("qdrant.payload_indexes_ensured", collection=self.collection)

    async def upsert(self, chunks: list[Chunk]) -> None:
        await self.ensure_collection()

        points = []
        for chunk in chunks:
            if not chunk.embedding:
                continue

            payload: dict[str, Any] = {
                # Explicit top-level fields for reliable filtering
                "chunk_id": chunk.id,
                "doc_id": chunk.doc_id,
                "content": chunk.content,
                "chunk_index": chunk.chunk_index,
                # All chunk metadata fields (source, department, title,
                # author, trust_score, created_at, url, tags, version,
                # updated_at, chunk_strategy, and any doc.metadata extras)
                **chunk.metadata,
            }

            point_kwargs: dict[str, Any] = {
                "id": chunk.id,
                "vector": {"dense": chunk.embedding},
                "payload": payload,
            }
            if chunk.sparse_vector:
                indices = list(chunk.sparse_vector.keys())
                values = list(chunk.sparse_vector.values())
                point_kwargs["vector"]["sparse"] = {
                    "indices": indices,
                    "values": values,
                }

            points.append(PointStruct(**point_kwargs))

        if points:
            await self.client.upsert(collection_name=self.collection, points=points)
            log.info("qdrant.upserted", count=len(points))

    async def delete_collection(self) -> None:
        await self.client.delete_collection(self.collection)
