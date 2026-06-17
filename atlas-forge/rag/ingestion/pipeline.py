"""End-to-end ingestion pipeline.

Orchestrates: load → normalize → chunk → deduplicate → embed → index → CLaRa encode.

Usage (from CLI):
    python -m rag.ingestion.pipeline --source datasets/
"""

from __future__ import annotations

import argparse
import asyncio
import os
import uuid
from pathlib import Path

import structlog

from rag.ingestion.loaders import load_all_sources
from rag.ingestion.normalizers import normalize_document_text
from rag.ingestion.chunkers import get_chunker
from rag.ingestion.deduplication import ChunkDeduplicator, exact_dedup
from rag.ingestion.graph_loader import load_graph_data
from rag.embedding.models import EmbeddingModel
from rag.indexing.qdrant_indexer import QdrantIndexer
from rag.indexing.chroma_indexer import ChromaIndexer
from rag.indexing.opensearch_indexer import OpenSearchIndexer
from rag.indexing.neo4j_indexer import Neo4jIndexer
from rag.schemas import Document, Chunk
from rag.compression.clara import get_compressor

log = structlog.get_logger(__name__)

BATCH_SIZE = 32
CLARA_COLLECTION = os.getenv("QDRANT_CLARA_COLLECTION", "clara_memory_index")
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
DENSE_DIM = int(os.getenv("QDRANT_VECTOR_DIM", "1024"))  # bge-large-en-v1.5


class IngestionPipeline:
    """Orchestrates the full ingestion pipeline."""

    def __init__(
        self,
        chunk_strategy: str = "recursive",
        embed_model: str = "BAAI/bge-large-en-v1.5",
    ):
        self.chunker = get_chunker(chunk_strategy)
        self.embedder = EmbeddingModel(model_name=embed_model)
        self.deduplicator = ChunkDeduplicator(threshold=0.85)
        self.qdrant = QdrantIndexer()
        self.chroma = ChromaIndexer()
        self.opensearch = OpenSearchIndexer()
        self.neo4j = Neo4jIndexer()

    async def run(self, source_dir: Path) -> dict:
        """Run the complete pipeline and return ingestion stats."""
        stats: dict = {
            "documents": 0, "chunks_raw": 0, "chunks_deduped": 0,
            "qdrant": 0, "chroma": 0, "opensearch": 0,
            "neo4j_entities": 0, "neo4j_edges": 0,
            "clara_memory": 0,
        }

        # ── Phase 1: Document ingestion ───────────────────────────────────────
        batch: list[Chunk] = []

        for doc in load_all_sources(source_dir):
            doc.content = normalize_document_text(doc.content)
            stats["documents"] += 1

            chunks = self.chunker.chunk(doc)
            stats["chunks_raw"] += len(chunks)
            batch.extend(chunks)

            if len(batch) >= BATCH_SIZE:
                await self._process_batch(batch, stats)
                batch = []

        if batch:
            await self._process_batch(batch, stats)

        # ── Phase 2: Graph ingestion ──────────────────────────────────────────
        try:
            nodes, edges = load_graph_data(source_dir)
            if nodes or edges:
                await self.neo4j.ensure_constraints()
                await self.neo4j.upsert_entities(nodes)
                await self.neo4j.upsert_edges(edges)
                stats["neo4j_entities"] = len(nodes)
                stats["neo4j_edges"] = len(edges)
                log.info("ingestion.graph_phase_complete",
                         entities=len(nodes), edges=len(edges))
        except Exception as exc:
            log.error("ingestion.graph_phase_failed", error=str(exc))

        # ── Phase 3: CLaRa memory encoding ───────────────────────────────────
        # Encode every other chunk into compressed memory representations and
        # store them in the dedicated clara_memory_index Qdrant collection.
        # Sampling every other chunk (::2) approximates the 4x compression
        # ratio: we store half the chunks, each compressed to ~25% size.
        try:
            clara_count = await self._ingest_clara_memory(source_dir)
            stats["clara_memory"] = clara_count
            log.info("ingestion.clara_phase_complete", encoded=clara_count)
        except Exception as exc:
            log.error("ingestion.clara_phase_failed", error=str(exc))

        log.info("ingestion.complete", **stats)
        return stats

    async def _process_batch(self, chunks: list[Chunk], stats: dict) -> list[Chunk]:
        # Deduplicate
        chunks = exact_dedup(chunks)
        chunks = self.deduplicator.deduplicate(chunks)
        stats["chunks_deduped"] += len(chunks)

        # Embed (dense vectors)
        chunks = await self.embedder.embed_chunks(chunks)

        # Index into all stores
        await asyncio.gather(
            self.qdrant.upsert(chunks),
            self.chroma.upsert(chunks),
            self.opensearch.index(chunks),
            return_exceptions=True,
        )
        stats["qdrant"] += len(chunks)
        stats["chroma"] += len(chunks)
        stats["opensearch"] += len(chunks)

        return chunks

    async def _ingest_clara_memory(self, source_dir: Path) -> int:
        """Encode chunks into CLaRa memory representations and index in Qdrant.

        Loads all source documents, re-chunks them (same strategy as Phase 1),
        samples every other chunk (``[::2]``), encodes each with ClaraCompressor,
        embeds the encoded text, and upserts into ``clara_memory_index``.

        Returns:
            Number of CLaRa memory entries written.
        """
        from qdrant_client import AsyncQdrantClient
        from qdrant_client.models import Distance, PointStruct, VectorParams

        compressor = get_compressor()
        qdrant = AsyncQdrantClient(url=QDRANT_URL)

        # Ensure clara_memory_index collection exists
        try:
            existing = {c.name for c in (await qdrant.get_collections()).collections}
            if CLARA_COLLECTION not in existing:
                await qdrant.create_collection(
                    collection_name=CLARA_COLLECTION,
                    vectors_config=VectorParams(size=DENSE_DIM, distance=Distance.COSINE),
                )
                log.info("ingestion.clara_collection_created", collection=CLARA_COLLECTION)
        except Exception as exc:
            log.warning("ingestion.clara_collection_setup_failed", error=str(exc))
            await qdrant.close()
            return 0

        encoded_count = 0
        try:
            for doc in load_all_sources(source_dir):
                doc.content = normalize_document_text(doc.content)
                chunks = self.chunker.chunk(doc)

                # Sample every other chunk — approximates 4x compression ratio
                sampled = chunks[::2]
                if not sampled:
                    continue

                for chunk in sampled:
                    try:
                        encoded_text = await compressor.encode_memory(chunk.content)
                        embedding = await self.embedder.embed_query(encoded_text)

                        point = PointStruct(
                            id=str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.id)),
                            vector=embedding,
                            payload={
                                "doc_id": chunk.doc_id,
                                "original_text": chunk.content[:512],
                                "encoded_text": encoded_text,
                            },
                        )
                        await qdrant.upsert(
                            collection_name=CLARA_COLLECTION,
                            points=[point],
                        )
                        encoded_count += 1
                    except Exception as exc:
                        log.warning(
                            "ingestion.clara_chunk_failed",
                            chunk_id=chunk.id,
                            error=str(exc),
                        )
        finally:
            await qdrant.close()

        return encoded_count


async def main(source: str):
    pipeline = IngestionPipeline()
    stats = await pipeline.run(Path(source))
    print(f"\nIngestion complete: {stats}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="datasets/")
    args = parser.parse_args()
    asyncio.run(main(args.source))
