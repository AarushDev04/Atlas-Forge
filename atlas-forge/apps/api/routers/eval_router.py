"""GET /api/v1/eval — run and return evaluation results."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import structlog
from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel

from apps.api.rate_limiter import limiter
from observability.metrics import update_eval_scores

log = structlog.get_logger(__name__)
router = APIRouter()

_eval_status = {"running": False, "last_results": None}


class EvalResponse(BaseModel):
    status: str
    results: dict | None = None


@router.post("/eval/run")
@limiter.limit("3/hour")
async def run_eval(request: Request, background_tasks: BackgroundTasks, limit: int = 50) -> EvalResponse:
    """Trigger a Ragas evaluation run in the background."""
    if _eval_status["running"]:
        return EvalResponse(status="running", results=None)

    async def _run():
        from evals.ragas_suite import run_ragas_eval
        _eval_status["running"] = True
        try:
            results = await run_ragas_eval(limit=limit)
            _eval_status["last_results"] = results
            update_eval_scores({k: v for k, v in results.items() if isinstance(v, float)})
        except Exception as exc:
            log.error("eval.failed", error=str(exc))
            _eval_status["last_results"] = {"error": str(exc)}
        finally:
            _eval_status["running"] = False

    background_tasks.add_task(_run)
    return EvalResponse(status="started", results=None)


@router.get("/eval/results")
async def get_eval_results() -> EvalResponse:
    return EvalResponse(
        status="running" if _eval_status["running"] else "idle",
        results=_eval_status["last_results"],
    )
