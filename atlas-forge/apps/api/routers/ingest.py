"""POST /api/v1/ingest — trigger ingestion pipeline."""

from __future__ import annotations

import asyncio
from pathlib import Path

import structlog
from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel

from apps.api.rate_limiter import limiter

log = structlog.get_logger(__name__)
router = APIRouter()

_ingest_status = {"running": False, "last_result": None}


class IngestRequest(BaseModel):
    source_dir: str = "datasets"
    chunk_strategy: str = "recursive"


class IngestResponse(BaseModel):
    status: str
    message: str


@router.post("/ingest", response_model=IngestResponse)
@limiter.limit("5/hour")
async def trigger_ingestion(
    request: Request,
    body: IngestRequest,
    background_tasks: BackgroundTasks,
) -> IngestResponse:
    """Trigger the ingestion pipeline in the background."""
    if _ingest_status["running"]:
        return IngestResponse(status="running", message="Ingestion already in progress.")

    async def _run():
        from rag.ingestion.pipeline import IngestionPipeline
        _ingest_status["running"] = True
        try:
            pipeline = IngestionPipeline(chunk_strategy=body.chunk_strategy)
            result = await pipeline.run(Path(body.source_dir))
            _ingest_status["last_result"] = result
            log.info("ingest.complete", **result)
        except Exception as exc:
            log.error("ingest.failed", error=str(exc))
        finally:
            _ingest_status["running"] = False

    background_tasks.add_task(_run)
    return IngestResponse(status="started", message="Ingestion pipeline started in background.")


@router.get("/ingest/status")
async def ingest_status():
    return _ingest_status
