"""Chroma indexer — experimentation and rapid prototyping store."""

from __future__ import annotations

import os

import structlog

from rag.schemas import Chunk

log = structlog.get_logger(__name__)

CHROMA_HOST = os.getenv("CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.getenv("CHROMA_PORT", "8001"))
COLLECTION_NAME = os.getenv("CHROMA_COLLECTION", "atlas_forge_dev")


class ChromaIndexer:
    """Write chunks (with embeddings) into a Chroma collection."""

    def __init__(self):
        self._client = None
        self._collection = None

    @property
    def client(self):
        if self._client is None:
            import chromadb
            self._client = chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)
        return self._client

    @property
    def collection(self):
        if self._collection is None:
            self._collection = self.client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection

    async def upsert(self, chunks: list[Chunk]) -> None:
        """Upsert chunks into Chroma (sync call wrapped for async compatibility)."""
        import asyncio

        def _sync_upsert():
            ids = [c.id for c in chunks if c.embedding]
            embeddings = [c.embedding for c in chunks if c.embedding]
            documents = [c.content for c in chunks if c.embedding]
            metadatas = [
                {k: str(v) if not isinstance(v, (str, int, float, bool)) else v
                 for k, v in c.metadata.items()}
                for c in chunks if c.embedding
            ]
            if ids:
                self.collection.upsert(
                    ids=ids,
                    embeddings=embeddings,
                    documents=documents,
                    metadatas=metadatas,
                )

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _sync_upsert)
        log.info("chroma.upserted", count=sum(1 for c in chunks if c.embedding))

    async def query(
        self,
        embedding: list[float],
        n_results: int = 10,
        where: dict | None = None,
    ) -> list[dict]:
        """Query Chroma with a dense embedding."""
        import asyncio

        def _sync_query():
            kwargs = {"query_embeddings": [embedding], "n_results": n_results}
            if where:
                kwargs["where"] = where
            return self.collection.query(**kwargs)

        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, _sync_query)

        hits = []
        for i in range(len(result["ids"][0])):
            hits.append({
                "id": result["ids"][0][i],
                "content": result["documents"][0][i],
                "score": 1 - result["distances"][0][i],
                "metadata": result["metadatas"][0][i],
                "source_branch": "dense",
            })
        return hits
