"""OpenSearch indexer — BM25 lexical search with full metadata support.

Indexed metadata fields (all keyword/filterable):
  doc_id, chunk_id, source, department, author, title, url
  chunk_index (integer), version (integer)
  trust_score (float)
  created_at, updated_at (date)
  tags (keyword list)
"""

from __future__ import annotations

import os

import structlog

from rag.schemas import Chunk

log = structlog.get_logger(__name__)

OPENSEARCH_URL = os.getenv("OPENSEARCH_URL", "http://localhost:9200")
INDEX_NAME = os.getenv("OPENSEARCH_INDEX", "atlas_forge_bm25")

INDEX_MAPPING = {
    "settings": {
        "analysis": {
            "analyzer": {
                "english_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": ["lowercase", "english_stop", "english_stemmer"],
                }
            },
            "filter": {
                "english_stop": {"type": "stop", "stopwords": "_english_"},
                "english_stemmer": {"type": "stemmer", "language": "english"},
            },
        },
        "similarity": {
            "bm25": {"type": "BM25", "k1": 1.2, "b": 0.75}
        },
    },
    "mappings": {
        "properties": {
            # Searchable text
            "content":      {"type": "text", "analyzer": "english_analyzer", "similarity": "bm25"},
            "title":        {"type": "text", "analyzer": "english_analyzer"},
            # Filterable keywords
            "doc_id":       {"type": "keyword"},
            "chunk_id":     {"type": "keyword"},
            "source":       {"type": "keyword"},
            "department":   {"type": "keyword"},
            "author":       {"type": "keyword"},
            "url":          {"type": "keyword"},
            "tags":         {"type": "keyword"},     # multi-value keyword
            "chunk_strategy": {"type": "keyword"},
            # Filterable numerics
            "chunk_index":  {"type": "integer"},
            "version":      {"type": "integer"},
            "trust_score":  {"type": "float"},
            # Filterable dates
            "created_at":   {"type": "date"},
            "updated_at":   {"type": "date"},
        }
    },
}

# All metadata keys written into the document _source
_METADATA_WHITELIST = {
    "source", "department", "title", "author", "url", "tags",
    "chunk_strategy", "chunk_index", "version", "trust_score",
    "created_at", "updated_at",
}


def _get_client():
    from opensearchpy import OpenSearch
    return OpenSearch(hosts=[OPENSEARCH_URL], timeout=30)


class OpenSearchIndexer:
    """BM25 index adapter for OpenSearch."""

    def __init__(self):
        self._client = None

    @property
    def client(self):
        if self._client is None:
            self._client = _get_client()
        return self._client

    async def ensure_index(self) -> None:
        import asyncio

        def _sync():
            if not self.client.indices.exists(INDEX_NAME):
                self.client.indices.create(index=INDEX_NAME, body=INDEX_MAPPING)
                log.info("opensearch.index_created", index=INDEX_NAME)

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _sync)

    async def index(self, chunks: list[Chunk]) -> None:
        await self.ensure_index()
        import asyncio
        from opensearchpy.helpers import bulk

        def _sync_index():
            actions = []
            for chunk in chunks:
                source: dict = {
                    "content": chunk.content,
                    "doc_id": chunk.doc_id,
                    "chunk_id": chunk.id,
                    "chunk_index": chunk.chunk_index,
                }
                # Include all whitelisted metadata fields
                for k in _METADATA_WHITELIST:
                    v = chunk.metadata.get(k)
                    if v is not None:
                        source[k] = v

                actions.append({
                    "_index": INDEX_NAME,
                    "_id": chunk.id,
                    "_source": source,
                })
            if actions:
                bulk(self.client, actions)

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _sync_index)
        log.info("opensearch.indexed", count=len(chunks))

    async def search(self, query: str, top_k: int = 100, filters: dict | None = None) -> list[dict]:
        import asyncio

        def _sync_search():
            must_clauses = [{"match": {"content": {"query": query}}}]
            filter_clauses = []
            if filters:
                for field, value in filters.items():
                    if isinstance(value, list):
                        # tags: match any
                        filter_clauses.append({"terms": {field: value}})
                    else:
                        filter_clauses.append({"term": {field: value}})

            body = {
                "size": top_k,
                "query": {
                    "bool": {
                        "must": must_clauses,
                        "filter": filter_clauses,
                    }
                },
                "highlight": {"fields": {"content": {"number_of_fragments": 2}}},
            }
            return self.client.search(index=INDEX_NAME, body=body)

        loop = asyncio.get_running_loop()
        raw = await loop.run_in_executor(None, _sync_search)

        hits = []
        for hit in raw["hits"]["hits"]:
            src = hit["_source"]
            hits.append({
                "id": hit["_id"],
                "content": src.get("content", ""),
                "doc_id": src.get("doc_id", ""),
                "score": hit["_score"],
                "metadata": {k: v for k, v in src.items() if k != "content"},
                "source_branch": "sparse",
            })
        return hits
