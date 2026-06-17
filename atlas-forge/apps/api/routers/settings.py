"""GET /api/v1/settings — read-only system configuration.

Returns safe, non-secret configuration values so the frontend Settings
page can show what models and services are active.

NEVER expose secrets (passwords, API keys, tokens) through this endpoint.
"""

from __future__ import annotations

import os

import structlog
from fastapi import APIRouter
from pydantic import BaseModel

log = structlog.get_logger(__name__)
router = APIRouter()


class SettingsResponse(BaseModel):
    # LLM
    llm_model: str
    llm_fast_model: str
    # Embeddings
    embedding_model: str
    sparse_embedding_model: str
    reranker_model: str
    vector_dim: int
    # Databases (URLs only — no credentials)
    qdrant_url: str
    qdrant_collection: str
    qdrant_clara_collection: str
    opensearch_url: str
    opensearch_index: str
    neo4j_uri: str
    redis_url: str
    # Retrieval tuning
    fusion_method: str
    top_k_dense: int
    top_k_sparse: int
    top_k_graph: int
    top_k_rerank: int
    compression_min_words: int
    max_retrieval_iterations: int
    # Guardrails
    guardrails_enabled: bool
    pii_detection_enabled: bool
    jailbreak_detection_enabled: bool
    toxicity_threshold: float
    # Evals
    eval_faithfulness_threshold: float
    eval_recall_threshold: float
    # System
    environment: str
    checkpointer_type: str
    auth_enabled: bool
    version: str


def _masked_url(url: str) -> str:
    """Mask credentials in connection strings, e.g. redis://:secret@host → redis://***@host."""
    if "@" in url:
        scheme_rest = url.split("@", 1)
        scheme = scheme_rest[0].rsplit(":", 1)[0]
        host = scheme_rest[1]
        return f"{scheme}:***@{host}"
    return url


@router.get("/settings", response_model=SettingsResponse)
async def get_settings() -> SettingsResponse:
    """Return the current (non-secret) system configuration."""
    return SettingsResponse(
        # LLM
        llm_model=os.getenv("LLM_MODEL", "not configured"),
        llm_fast_model=os.getenv("LLM_FAST_MODEL", os.getenv("LLM_MODEL", "not configured")),
        # Embeddings
        embedding_model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-large-en-v1.5"),
        sparse_embedding_model=os.getenv("SPARSE_EMBEDDING_MODEL", "naver/splade-v3"),
        reranker_model=os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3"),
        vector_dim=int(os.getenv("QDRANT_VECTOR_DIM", "1024")),
        # Databases
        qdrant_url=os.getenv("QDRANT_URL", "http://localhost:6333"),
        qdrant_collection=os.getenv("QDRANT_COLLECTION", "atlas_forge"),
        qdrant_clara_collection=os.getenv("QDRANT_CLARA_COLLECTION", "clara_memory_index"),
        opensearch_url=os.getenv("OPENSEARCH_URL", "http://localhost:9200"),
        opensearch_index=os.getenv("OPENSEARCH_INDEX", "atlas_forge_bm25"),
        neo4j_uri=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        redis_url=_masked_url(os.getenv("REDIS_URL", "redis://localhost:6379/0")),
        # Retrieval
        fusion_method=os.getenv("FUSION_METHOD", "rrf"),
        top_k_dense=int(os.getenv("TOP_K_DENSE", "100")),
        top_k_sparse=int(os.getenv("TOP_K_SPARSE", "100")),
        top_k_graph=int(os.getenv("TOP_K_GRAPH", "50")),
        top_k_rerank=int(os.getenv("TOP_K_RERANK", "10")),
        compression_min_words=int(os.getenv("COMPRESSION_MIN_WORDS", "200")),
        max_retrieval_iterations=int(os.getenv("MAX_RETRIEVAL_ITERATIONS", "3")),
        # Guardrails
        guardrails_enabled=os.getenv("GUARDRAILS_ENABLED", "true").lower() == "true",
        pii_detection_enabled=os.getenv("PII_DETECTION_ENABLED", "true").lower() == "true",
        jailbreak_detection_enabled=os.getenv("JAILBREAK_DETECTION_ENABLED", "true").lower() == "true",
        toxicity_threshold=float(os.getenv("TOXICITY_THRESHOLD", "0.7")),
        # Evals
        eval_faithfulness_threshold=float(os.getenv("EVAL_FAITHFULNESS_THRESHOLD", "0.85")),
        eval_recall_threshold=float(os.getenv("EVAL_RECALL_THRESHOLD", "0.80")),
        # System
        environment=os.getenv("ENVIRONMENT", "development"),
        checkpointer_type=os.getenv("LANGGRAPH_CHECKPOINTER_TYPE", "memory"),
        auth_enabled=os.getenv("API_AUTH_ENABLED", "true").lower() == "true",
        version="0.1.0",
    )
