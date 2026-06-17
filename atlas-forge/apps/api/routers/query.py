"""POST /api/v1/query — main query endpoint."""

from __future__ import annotations

import time
import uuid

import structlog
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from agents.graph import graph
from apps.api.rate_limiter import limiter
from guardrails.input.pii import check_pii
from guardrails.input.jailbreak import check_jailbreak
from observability.langfuse_client import TraceContext, log_feedback
from observability.metrics import record_query, active_queries_gauge

log = structlog.get_logger(__name__)
router = APIRouter()


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    conversation_id: str | None = None
    filters: dict | None = None


class CitationResponse(BaseModel):
    doc_id: str
    chunk_id: str
    title: str
    source: str
    department: str
    excerpt: str
    score: float
    # Metadata proof fields — provide verifiable context provenance
    page_index: int | None = None       # position of chunk within document
    author: str | None = None           # document author
    created_at: str | None = None       # document creation date (ISO)
    url: str | None = None              # source URL or path
    version: int | None = None          # document version
    trust_score: float | None = None    # ingestion-time quality score
    relevance_note: str | None = None   # LLM explanation of why this was cited


class QueryResponse(BaseModel):
    answer: str
    citations: list[CitationResponse]
    confidence: float
    query_type: str
    conversation_id: str
    trace_id: str | None
    latency_ms: float
    # Ported from RAG-System-Max: cache layer metadata
    cache_type: str                 # "exact" | "semantic" | "miss"
    # Ported from RAG-System-Max: per-step pipeline telemetry
    telemetry: list[str]            # e.g. ["cache:miss", "retrieved:12", ...]


@router.post("/query", response_model=QueryResponse)
@limiter.limit("20/minute")
async def query_endpoint(request: Request, body: QueryRequest) -> QueryResponse:
    """Run the full Atlas Forge agent pipeline for a user query."""
    start = time.time()
    conversation_id = body.conversation_id or str(uuid.uuid4())

    # Input guardrails
    pii_result = await check_pii(body.query)
    jb_result = await check_jailbreak(body.query)

    query_text = pii_result.get("sanitized_text") or body.query

    if not jb_result["passed"]:
        raise HTTPException(
            status_code=400,
            detail=f"Query rejected: {jb_result['reason']}",
        )

    active_queries_gauge.inc()
    trace_id = None

    try:
        with TraceContext(
            name="query",
            session_id=conversation_id,
            metadata={"query": query_text[:100]},
        ) as trace:
            trace_id = trace.trace_id

            result = await graph.ainvoke(
                {
                    "query": query_text,
                    "conversation_id": conversation_id,
                    "messages": [],
                    "filters": body.filters or None,
                    "cache_hit": False,
                    "cache_type": "miss",
                    "context_safe": True,
                    "raw_context": None,
                    "compressed_context": None,
                    "metadata_filters": None,
                    "active_filters": None,
                    "telemetry": [],
                },
                config={"configurable": {"thread_id": conversation_id}},
            )

            answer = result.get("answer", "")
            raw_citations = result.get("citations", [])
            confidence = float(result.get("confidence", 0.5))
            query_type = result.get("query_type", "simple")
            cache_type = result.get("cache_type", "miss")
            telemetry = result.get("telemetry", [])

            if trace:
                trace.score("confidence", confidence)

    except Exception as exc:
        log.error("query.failed", error=str(exc), query=query_text[:80])
        raise HTTPException(status_code=500, detail="Query processing failed.")
    finally:
        active_queries_gauge.dec()

    elapsed = (time.time() - start) * 1000
    record_query(query_type=query_type, status="success", latency_s=elapsed / 1000)

    citations = [
        CitationResponse(
            doc_id=c.get("doc_id", ""),
            chunk_id=c.get("chunk_id", ""),
            title=c.get("title", ""),
            source=c.get("source", ""),
            department=c.get("department", ""),
            excerpt=c.get("excerpt", "")[:300],
            score=float(c.get("score", 0.0)),
            page_index=c.get("page_index"),
            author=c.get("author"),
            created_at=c.get("created_at"),
            url=c.get("url"),
            version=c.get("version"),
            trust_score=c.get("trust_score"),
            relevance_note=c.get("relevance_note"),
        )
        for c in raw_citations
    ]

    log.info(
        "query.complete",
        query=query_text[:80],
        query_type=query_type,
        cache_type=cache_type,
        confidence=confidence,
        citations=len(citations),
        telemetry=telemetry,
        latency_ms=round(elapsed, 1),
    )

    return QueryResponse(
        answer=answer,
        citations=citations,
        confidence=confidence,
        query_type=query_type,
        conversation_id=conversation_id,
        trace_id=trace_id,
        latency_ms=elapsed,
        cache_type=cache_type,
        telemetry=telemetry,
    )
